"""Turns a LaTeX document into a PDF with whichever LaTeX is installed."""
import os
import shutil
import subprocess
import tempfile

COMPILERS = (
    ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "circuit.tex"],
    ["tectonic", "circuit.tex"],  # downloads missing packages itself
)


def compile_pdf(source, path):
    """Write the PDF of `source` to `path`. Raises RuntimeError saying what LaTeX complained about."""
    problems = []
    for command in COMPILERS:
        if not shutil.which(command[0]):
            continue
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "circuit.tex"), "w", encoding="utf-8") as f:
                f.write(source)
            try:
                result = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, timeout=120)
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
