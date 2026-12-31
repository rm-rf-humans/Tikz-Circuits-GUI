"""Turns a LaTeX document into a PDF with whichever LaTeX is installed."""
import os
import shutil
import subprocess
import sys
import tempfile

COMPILERS = (
    ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "circuit.tex"],
    ["tectonic", "circuit.tex"],  # downloads missing packages itself
)
# Apps opened from Finder don't get the PATH of a terminal
MAC_FOLDERS = ["/Library/TeX/texbin", "/opt/homebrew/bin", "/usr/local/bin"]


def latex_environment():
    env = dict(os.environ)
    if sys.platform == "darwin":
        env["PATH"] = os.pathsep.join([env.get("PATH", os.defpath), *MAC_FOLDERS])
    if getattr(sys, "frozen", False):  # the packaged Linux app's own libraries would break LaTeX
        env.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    return env


def compile_pdf(source, path):
    """Write the PDF of `source` to `path`. Raises RuntimeError saying what LaTeX complained about."""
    problems = []
    env = latex_environment()
    for command in COMPILERS:
        program = shutil.which(command[0], path=env.get("PATH"))
        if not program:
            continue
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "circuit.tex"), "w", encoding="utf-8") as f:
                f.write(source)
            try:
                result = subprocess.run([program, *command[1:]], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                problems.append(f"{command[0]} took too long.")
                continue
            if result.returncode == 0:
                shutil.copyfile(os.path.join(folder, "circuit.pdf"), path)
                return
        lines = result.stdout.decode(errors="replace").splitlines()
        reason = next((line for line in lines if line.startswith(("!", "error:"))), "unknown error")
        problems.append(f"{command[0]}: {reason}")
    raise RuntimeError("\n".join(problems) or "No LaTeX found. Install TeX Live, MiKTeX or Tectonic, "
                                              "or use Export TikZ and compile the file elsewhere.")
