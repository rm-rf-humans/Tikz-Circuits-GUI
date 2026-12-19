# Tikz Circuits GUI (Alpha)
I luved doing my digital logic assignments in LaTeX; however, it took me so much time doing that manually, and available tools did not rlly help me. For that reason, I've decided to build my own tool out of the blue! **Still lots of improvements needed.**

https://github.com/user-attachments/assets/dbaecbd9-bba6-479d-9b57-e355bcf90986

## Installation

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

## Wiring
No need to pick a tool first:
- **Drag from any pin** to another pin or onto a wire. Or click the pin, then click the target.
- Wires route themselves at right angles, around parts, and follow when you move or rotate something.
- While wiring, click empty space to place a corner yourself, double-click to end the wire there, `Esc` to cancel.
- To branch, double-click a wire or click an existing branch dot (dragging the dot moves it).

Parts and labels can be dragged with any tool active; there is no need to switch to Select.

## Math in labels
Put LaTeX math between `$` signs in a text label (or in an input/output name) and it is drawn on the canvas, e.g. `$F = \overline{A \cdot B} \oplus C_{in}$`. Double-click to edit the source. The export contains exactly what you typed.

## Gate styles
**Properties > Style** switches every gate in the circuit, wired or not: US (ANSI), IEC (European rectangles with `&`, `≥1`, `=1`) or CDH (US with a pointed AND/NAND). The export uses the matching TikZ shapes.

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
| Select tool          | `V` or `Esc`         |
| Wire tool            | `W`                  |
| Text tool            | `T`                  |
| Rotate selected      | `R` or `Ctrl + R`    |
| Move selected by one grid cell | Arrow keys |
| Delete selected      | `Delete` or `Backspace` |
| Undo / Redo          | `Ctrl + Z` / `Ctrl + Shift + Z` |
| Duplicate selected   | `Ctrl + D`           |
| Select all           | `Ctrl + A`           |
| Zoom in / out        | `Ctrl + Wheel`, trackpad pinch, `Ctrl + =` / `Ctrl + -` |
| Reset zoom           | `Ctrl + 0`           |
| Toggle grid display  | `G`                  |
| Dark / light mode    | `Ctrl + Shift + D`   |
| Toggle rulers        | `Shift + R`          |
| Add guide line       | Click a ruler (drag to move, right-click to remove) |
| Rename input/output, edit text | Double-click it |

On a Mac, `Ctrl` is `Cmd`.

## To-Do List
- [x] ~~Drifitng happens while wiring the outputs (Bug)~~
- [x] ~~Drifting from the gates' output while wiring in y-direction (Bug)~~
- [x] ~~Auto-detection of wires' crossings~~ (ending a wire on a wire joins it with a dot; plain crossings stay unconnected)
- [x] ~~Rotation of gates still buggy (inputs and outputs of the gates do NOT rotate)~~
- [x] ~~More digital components~~ (BUF, multi-input gates, inputs/outputs, D/T/JK/SR flip-flops, MUX 2:1 & 4:1, decoder 2:4, half & full adder)
- [ ] More styles and formats
- [x] ~~Zooming in and out~~
- [x] ~~Auto alignment of gates~~ (dragged parts snap to the grid and guides)
- [x] ~~Completing the "Rulers" functionality~~
- [x] ~~The ability to add text~~
- [x] ~~Multi-wiring from the same Node/Wire~~
- [ ] Save / Open circuits
