# CommandJob

TLC reached 717 states, more than the chart budget of 500, so the chart draws only the bug paths: 13 states and 12 arrows.

## PipeWaitEnds breaks
The shortest path has 6 steps:
0. live / no request
1. an Update() call starts: live / no request, Update in flight
2. a request arrives: live / pipe waits (deadline), Update in flight
3. Update takes the queue: live / pipe waits (deadline)
4. Update claims the job: live / pipe waits (deadline), verb running
5. the verb blocks forever: live / pipe waits (deadline), verb hung
6. the deadline passes while the verb runs: live / pipe waits (no deadline), verb hung

## NoUseAfterFree breaks
The shortest path has 6 steps:
0. live / no request
1. an Update() call starts: live / no request, Update in flight
2. Premiere calls Disconnect: Disconnect waiting for pipe thread / no request, Update in flight
3. the pipe thread exits: Disconnect waiting for pipe thread / pipe thread gone, Update in flight
4. Disconnect joins the pipe thread: Disconnect past join / pipe thread gone, Update in flight
5. the bridge is freed: freed / pipe thread gone, Update in flight
6. Update takes the queue: freed / pipe thread gone, Update used the freed bridge

## DisconnectReturns breaks
The shortest path has 7 steps:
0. live / no request
1. an Update() call starts: live / no request, Update in flight
2. a request arrives: live / pipe waits (deadline), Update in flight
3. Update takes the queue: live / pipe waits (deadline)
4. Update claims the job: live / pipe waits (deadline), verb running
5. the verb blocks forever: live / pipe waits (deadline), verb hung
6. the deadline passes while the verb runs: live / pipe waits (no deadline), verb hung
7. Premiere calls Disconnect: Disconnect waiting for pipe thread / pipe waits (no deadline), verb hung

## Rules that hold
TypeOK, ExpiredNeverRuns, NoDeadlock
