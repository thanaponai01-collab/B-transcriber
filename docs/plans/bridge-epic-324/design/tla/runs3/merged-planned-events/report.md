# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 7 states and 10 arrows.

## NoUseAfterFree breaks
The shortest path has 15 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. Premiere calls Update: live / quiet
4. a command request arrives: live / quiet
5. Update takes the queue: live / quiet
6. Update starts the command: live / a command is running
7. the pipe thread's wait ends: live / a command is running
8. Premiere calls Disconnect: Disconnect waits for callbacks / a command is running
9. no callback is inside: Disconnect stops the threads / a command is running
10. Disconnect sets stop and cancels I/O: Disconnect stops the threads / a command is running
11. the sender thread exits: Disconnect stops the threads / a command is running
12. the pipe thread exits: Disconnect stops the threads / a command is running
13. Disconnect joins the sender: Disconnect stops the threads / a command is running
14. Disconnect joins the pipe thread: Disconnect releases the host / a command is running
15. Disconnect releases the host suites: Disconnect releases the host / a command is running, host released

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoStringAfterRelease, DisconnectReturns, PipeThreadEnds, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
