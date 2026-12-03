# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 5 states and 6 arrows.

## DisconnectReturns breaks
The shortest path has 6 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. a callback fires: live / quiet
4. the callback checks it is accepted: live / a callback is about to copy a string
5. the host string call never returns: live / a callback is stuck in the host
6. Premiere calls Disconnect: Disconnect waits for callbacks / a callback is stuck in the host

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoUseAfterFree, NoStringAfterRelease, PipeThreadEnds, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
