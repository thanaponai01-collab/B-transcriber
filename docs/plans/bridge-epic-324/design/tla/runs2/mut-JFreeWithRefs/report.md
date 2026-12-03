# JFreeWithRefs

TLC reached 911 states, more than the chart budget of 500, so the chart draws only the bug paths: 7 states and 6 arrows.

## NoUseAfterFree breaks
The shortest path has 6 steps:
0. live / no request
1. an Update() call starts: live / no request, Update in flight
2. Premiere calls Disconnect: Disconnect waiting for pipe thread / no request, Update in flight
3. the pipe thread exits: Disconnect waiting for pipe thread / pipe thread gone, Update in flight
4. Disconnect joins the pipe thread: Disconnect past join / pipe thread gone, Update in flight
5. the bridge is freed: freed / pipe thread gone, Update in flight
6. Update takes the queue: freed / pipe thread gone, Update used the freed bridge

## Rules that hold
TypeOK, ExpiredNeverRuns, PipeWaitEnds, DisconnectReturns, NoDeadlock
