# JNoDeadlineAgain

TLC reached 618 states, more than the chart budget of 500, so the chart draws only the bug paths: 8 states and 7 arrows.

## PipeWaitEnds breaks
The shortest path has 6 steps:
0. live / no request
1. an Update() call starts: live / no request, Update in flight
2. a request arrives: live / pipe waits (deadline), Update in flight
3. Update takes the queue: live / pipe waits (deadline)
4. Update claims the job: live / pipe waits (deadline), verb running
5. the verb blocks forever: live / pipe waits (deadline), verb hung
6. the deadline passes while the verb runs: live / pipe waits (no deadline), verb hung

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
TypeOK, ExpiredNeverRuns, NoUseAfterFree, NoDeadlock
