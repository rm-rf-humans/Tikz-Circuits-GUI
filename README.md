# Tikz Circuits GUI (Beta)
I luved doing my digital logic assignments in LaTeX; however, it took me so much time doing that manually, and available tools did not rlly help me. For that reason, I've decided to build my own tool out of the blue! **This is a beta: please [report what breaks](https://github.com/rm-rf-humans/Tikz-Circuits-GUI/issues).**

https://github.com/user-attachments/assets/dbaecbd9-bba6-479d-9b57-e355bcf90986

| Dark, US style | Light, IEC style |
| :---: | :---: |
| ![The app in dark mode with a logic circuit and an electrical circuit in US style](docs/dark.png) | ![The same circuits in light mode and IEC style](docs/light.png) |

## Download
Get the file for your system from the [Releases page](https://github.com/rm-rf-humans/Tikz-Circuits-GUI/releases). Python is not needed.

| System | File | How to open it |
| :--- | :--- | :--- |
| macOS, Apple Silicon (M1 and later) | `Tikz-Circuits-GUI-macOS-Apple-Silicon.dmg` | Drag the app to Applications. The first time, macOS blocks it: go to **System Settings > Privacy & Security** and click **Open Anyway**. |
| macOS, Intel | `Tikz-Circuits-GUI-macOS-Intel.dmg` | Same as above. |
| Windows 10 and 11 (64-bit) | `Tikz-Circuits-GUI-Windows.zip` | Extract the whole folder, then run `Tikz-Circuits-GUI.exe`. If SmartScreen appears, click **More info > Run anyway**. |
| Linux (64-bit Intel/AMD) | `Tikz-Circuits-GUI-Linux.AppImage` | `chmod +x Tikz-Circuits-GUI-Linux.AppImage`, then run it. |

The warnings appear because the apps are not signed with a paid developer certificate.

Drawing and exporting TikZ need nothing else. **Export PDF** also needs LaTeX: TeX Live or MiKTeX with the `standalone` package, or [Tectonic](https://tectonic-typesetting.github.io).

## Run from source

### 1. Clone the Repository

```bash
git clone https://github.com/rm-rf-humans/Tikz-Circuits-GUI.git
cd Tikz-Circuits-GUI
```
### 2. Install the Dependencies
```bash
pip install -r requirements.txt
```
### 3. Run the Project
```bash
python main.py
```

## Workspace
- **Tools** (left): Selection, Hand, Zoom, Wire, Text, then one button per group of parts. Hold a part button to pick another part of its group.
- **Parts** (right): every part as a thumbnail. Click one, then click the canvas.
- **Properties** (right): position, rotation, inputs and value of the selected part. With nothing selected, Inputs and Value apply to the next part you place.
- Panels can be dragged, floated, stacked and closed; the **Window** menu brings them back. The layout is remembered.

## Saving
**Save** writes a `.circuit` file that **Open** reads back. Guide lines are saved too. You are asked about unsaved changes before closing, New or Open.

## Wiring
No need to pick a tool first:
- **Drag from any pin** to another pin or onto a wire. Or click the pin, then click the target.
- Wires route themselves at right angles, around parts, and follow when you move or rotate something.
- While wiring, click empty space to place a corner yourself, double-click to end the wire there, `Esc` to cancel.
- To branch, double-click a wire or click an existing branch dot (dragging the dot moves it).

Parts and labels can be dragged with any tool active; there is no need to switch to Select.

## Math in labels
Put LaTeX math between `$` signs in a text label (or in an input/output name) and it is drawn on the canvas, e.g. `$F = \overline{A \cdot B} \oplus C_{in}$`. Double-click to edit the source. Commands and math are exported as typed; outside math, characters such as `_`, `%` and `&` are escaped for you.

## Styles
**Properties > Style** switches the whole circuit: US, IEC (European rectangles with `&`, `≥1`, `=1`, box resistors, plain circles for sources) or CDH (US with a pointed AND/NAND). The export uses the matching TikZ shapes.

## Inputs and outputs
- **Properties > Inputs** sets the number of inputs of AND, OR, NAND, NOR, XOR and XNOR, from 2 to 32, before or after placing the gate. Wires on inputs you remove go too; undo brings them back.
- A gate has one output. To feed several parts, branch its wire.
- For anything else, place a **Block** (Digital Parts): a box with 1 to 32 inputs and 1 to 32 outputs and any name in **Value**, math included.

## Circuit parts
Resistor, capacitor, inductor, voltage and current source, diode and ground are under **Circuit Parts**. Type the value (math works) into **Properties > Value** before placing one, or double-click it later. Their pins can be wired in any direction.

## Shortcuts
Single keys work while the canvas has focus (click it once).

| Action               | Shortcut             |
| :------------------: | :------------------: |
| AND / NAND           | `A` / `Shift + A`    |
| OR / NOR             | `O` / `Shift + O`    |
| XOR / XNOR           | `X` / `Shift + X`    |
| NOT / BUF            | `N` / `Shift + N`    |
| INPUT / OUTPUT       | `I` / `Shift + I`    |
| D FF / JK FF         | `F` / `Shift + F`    |
| MUX 2:1 / MUX 4:1    | `M` / `Shift + M`    |
| Block (any inputs and outputs) | `B`        |
| Select tool          | `V` or `Esc`         |
| Wire tool            | `W`                  |
| Text tool            | `T`                  |
| Hand tool            | `H`, or hold `Space` and drag |
| Zoom tool            | `Z` (`Alt`-click zooms out) |
| Rotate selected      | `R` or `Ctrl + R`    |
| Move selected by one grid cell | Arrow keys |
| Delete selected      | `Delete` or `Backspace` |
| New / Open           | `Ctrl + N` / `Ctrl + O` |
| Save / Save As       | `Ctrl + S` / `Ctrl + Shift + S` |
| Undo / Redo          | `Ctrl + Z` / `Ctrl + Shift + Z` |
| Cut / Copy / Paste   | `Ctrl + X` / `Ctrl + C` / `Ctrl + V` |
| Duplicate selected   | `Ctrl + D`           |
| Select all           | `Ctrl + A`           |
| Zoom in / out        | `Ctrl + Wheel`, trackpad pinch, `Ctrl + =` / `Ctrl + -` |
| Fit circuit / 100%   | `Ctrl + 0` / `Ctrl + 1` |
| Export PDF           | `Ctrl + E`           |
| Toggle grid display  | `G`                  |
| Dark / light mode    | `Ctrl + Shift + D`   |
| Toggle rulers        | `Shift + R`          |
| Add guide line       | Drag out of a ruler, or click it (drag to move, right-click to remove) |
| Rename input/output, change a value, edit text | Double-click it |

On a Mac, `Ctrl` is `Cmd`.

## To-Do List
- [x] ~~Drifitng happens while wiring the outputs (Bug)~~
- [x] ~~Drifting from the gates' output while wiring in y-direction (Bug)~~
- [x] ~~Auto-detection of wires' crossings~~ (ending a wire on a wire joins it with a dot; plain crossings stay unconnected)
- [x] ~~Rotation of gates still buggy (inputs and outputs of the gates do NOT rotate)~~
- [x] ~~More digital components~~ (BUF, multi-input gates, inputs/outputs, D/T/JK/SR flip-flops, MUX 2:1 & 4:1, decoder 2:4, half & full adder, blocks with any number of inputs and outputs)
- [x] ~~More styles and formats~~ (US, IEC, CDH)
- [x] ~~Zooming in and out~~
- [x] ~~Auto alignment of gates~~ (dragged parts snap to the grid and guides)
- [x] ~~Completing the "Rulers" functionality~~
- [x] ~~The ability to add text~~
- [x] ~~Multi-wiring from the same Node/Wire~~
- [x] ~~Save / Open circuits~~
- [x] ~~Circuit parts~~ (resistor, capacitor, inductor, voltage and current source, diode, ground)

## Testing
`python tests/selfcheck.py` drives the app without a window and checks wiring, editing, saving and export.

## Releasing
Every push to `main` builds and tests all the apps on GitHub. To publish them as a release, push a tag:
```bash
git tag v0.2.0-beta && git push origin v0.2.0-beta
```
