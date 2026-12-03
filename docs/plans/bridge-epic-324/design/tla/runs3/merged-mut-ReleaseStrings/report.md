# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 11 states and 13 arrows.

## NoStringAfterRelease breaks
The shortest path has 16 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. a callback fires: live / quiet
4. the callback checks it is accepted: live / a callback is about to copy a string
5. Premiere calls Disconnect: Disconnect waits for callbacks / a callback is about to copy a string
6. the 1 s callback fence times out: Disconnect stops the threads / a callback is about to copy a string, fence timed out
7. Disconnect sets stop and cancels I/O: Disconnect stops the threads / a callback is about to copy a string, fence timed out
8. the sender thread exits: Disconnect stops the threads / a callback is about to copy a string, fence timed out
9. the pipe thread exits: Disconnect stops the threads / a callback is about to copy a string, fence timed out
10. Disconnect joins the sender: Disconnect stops the threads / a callback is about to copy a string, fence timed out
11. Disconnect joins the pipe thread: Disconnect waits for Update calls / a callback is about to copy a string, fence timed out
12. no Update call is inside: Disconnect releases the host / a callback is about to copy a string, fence timed out
13. Disconnect releases the host suites: Disconnect releases the host / a callback is about to copy a string, fence timed out, host released
14. Disconnect clears the slot and returns: Disconnect returned / a callback is about to copy a string, fence timed out, host released
15. Premiere calls Shutdown: Premiere shut the plugin down / a callback is about to copy a string, fence timed out, host released, strings released
16. the callback copies its string: Premiere shut the plugin down / fence timed out, host released, strings released

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoUseAfterFree, DisconnectReturns, PipeThreadEnds, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
