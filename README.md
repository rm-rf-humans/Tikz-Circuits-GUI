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

## Shortcuts
| Action               | Shortcut             |
| :------------------: | :------------------: |
| Set tool to "select" | `Ctrl + A`           |
| Set tool to "wire    | `Ctrl + W`           |
| Rotate selected gate | `Ctrl + R`           |
| Toggle grid display  | `Shift + G`          |
| Wiring Ortho on grids| `Shift + Ctrl`       |
| Orthogonal wiring    | `Shift`              |
| Cancel current wire  | `Esc`                |
| Set tool to "text"   | `Ctrl + T`           |
| Zoom in / out        | `Ctrl + Wheel`, `Ctrl + =` / `Ctrl + -` |
| Reset zoom           | `Ctrl + 0`           |
| Toggle rulers        | `R`                  |
| Add guide line       | Click a ruler (drag to move, right-click to remove) |
| Rename input/output  | Double-click it      |
| Edit text            | Double-click it      |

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
