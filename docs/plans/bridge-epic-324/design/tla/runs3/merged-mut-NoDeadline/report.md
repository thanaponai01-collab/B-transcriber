# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 7 states and 9 arrows.

## PipeThreadEnds breaks
The shortest path has 8 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. Premiere calls Update: live / quiet
4. a command request arrives: live / quiet
5. Update takes the queue: live / quiet
6. Update starts the command: live / a command is running
7. the command never returns: live / a command is stuck in the host
8. the deadline passes while the command runs: live / a command is stuck in the host, the pipe thread waits with no deadline

## DisconnectReturns breaks
The shortest path has 13 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. Premiere calls Update: live / quiet
4. a command request arrives: live / quiet
5. Update takes the queue: live / quiet
6. Update starts the command: live / a command is running
7. the command never returns: live / a command is stuck in the host
8. the deadline passes while the command runs: live / a command is stuck in the host, the pipe thread waits with no deadline
9. Premiere calls Disconnect: Disconnect waits for callbacks / a command is stuck in the host, the pipe thread waits with no deadline
10. no callback is inside: Disconnect stops the threads / a command is stuck in the host, the pipe thread waits with no deadline
11. Disconnect sets stop and cancels I/O: Disconnect stops the threads / a command is stuck in the host, the pipe thread waits with no deadline
12. the sender thread exits: Disconnect stops the threads / a command is stuck in the host, the pipe thread waits with no deadline
13. Disconnect joins the sender: Disconnect stops the threads / a command is stuck in the host, the pipe thread waits with no deadline

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoUseAfterFree, NoStringAfterRelease, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
