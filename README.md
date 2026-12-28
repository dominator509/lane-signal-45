# Lane Signal 45

## Run offline

Open `lane-signal-45.html` in a current desktop or mobile browser. Nothing to install and no internet connection is needed.

## Play

- Choose Start. The game runs a practice sequence before the 45-second round.
- Click or tap the matching lane on GO. Wait on WAIT.
- Use Pause and Resume to take a break. Abort ends the current round without adding a score.
- Open the spectator display to mirror the round and session scores in a second window. If it does not open, allow the popup for this local file and try again.
- Reaction times (GO→hit, excluding paused time) are shown per-run and on the scoreboard.

## Tests

Run `python -m pytest tests/test_reaction.py -v` (needs pytest, Playwright and Google Chrome).
