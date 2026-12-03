# RNoDropReport

TLC reached 7,340 states, more than the chart budget of 500, so the chart draws only the bug paths: 3 states and 5 arrows.

## GapsReported breaks
The shortest path has 10 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback appends to the ring: live / no client, sender idle
3. a callback fires: live / no client, sender idle
4. the callback appends to the ring: live / no client, sender idle
5. a callback fires: live / no client, sender idle
6. the callback appends to the ring: live / no client, sender idle
7. the client connects and asks to resume: live / client connected, sender idle
8. the sender picks up the connection: live / client connected, sender idle
9. the sender copies what the client is owed: live / client connected, sender sending
10. the client reads one message: live / client connected, sender sending

## Rules that hold
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, NoUseAfterFree, NoDeadlock
