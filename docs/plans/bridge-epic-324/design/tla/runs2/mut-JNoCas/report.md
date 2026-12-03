# JNoCas

TLC reached 1,003 states, more than the chart budget of 500, so the chart draws only the bug paths: 6 states and 5 arrows.

## ExpiredNeverRuns breaks
The shortest path has 5 steps:
0. live / no request
1. an Update() call starts: live / no request, Update in flight
2. a request arrives: live / pipe waits (deadline), Update in flight
3. Update takes the queue: live / pipe waits (deadline)
4. the deadline passes: live / answered (timeout)
5. Update claims the job: live / answered (timeout), verb running

## Rules that hold
TypeOK, PipeWaitEnds, DisconnectReturns, NoUseAfterFree, NoDeadlock
