# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 7 states and 11 arrows.

## NoUseAfterFree breaks
The shortest path has 14 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. Premiere calls Update: live / quiet
4. Premiere calls Disconnect: Disconnect waits for callbacks / quiet
5. no callback is inside: Disconnect stops the threads / quiet
6. Disconnect sets stop and cancels I/O: Disconnect stops the threads / quiet
7. the sender thread exits: Disconnect stops the threads / quiet
8. the pipe thread exits: Disconnect stops the threads / quiet
9. Disconnect joins the sender: Disconnect stops the threads / quiet
10. Disconnect joins the pipe thread: Disconnect waits for Update calls / quiet
11. the Update fence times out: Disconnect releases the host / fence timed out
12. Disconnect releases the host suites: Disconnect releases the host / fence timed out
13. Disconnect clears the slot and returns: Disconnect returned / fence timed out, bridge freed
14. Update takes the queue: Disconnect returned / fence timed out, bridge freed

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoStringAfterRelease, DisconnectReturns, PipeThreadEnds, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
