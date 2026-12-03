# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 4 states and 7 arrows.

## GapsReported breaks
The shortest path has 14 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. a callback fires: live / quiet
4. the callback checks it is accepted: live / a callback is about to copy a string
5. the callback copies its string: live / quiet
6. a callback fires: live / quiet
7. the callback checks it is accepted: live / a callback is about to copy a string
8. the callback copies its string: live / quiet
9. the callback claims a slot or drops the event: live / quiet
10. the callback publishes its slot: live / quiet
11. an event client connects: live / event client connected
12. the client gets hello: live / event client connected
13. the sender stamps the next event: live / event client connected
14. the client reads one message: live / event client connected

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, NoUseAfterFree, NoStringAfterRelease, DisconnectReturns, PipeThreadEnds, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
