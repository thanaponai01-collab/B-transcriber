# ROtherThreadAccepts

TLC reached 13,741 states, more than the chart budget of 500, so the chart draws only the bug paths: 4 states and 8 arrows.

## NoRepeatInConnection breaks
The shortest path has 11 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback appends to the ring: live / no client, sender idle
3. the client connects and asks to resume: live / client connected, sender idle
4. the sender picks up the connection: live / client connected, sender idle
5. the sender copies what the client is owed: live / client connected, sender sending
6. the client disconnects: live / no client, sender sending
7. the client connects and asks to resume: live / client connected, sender sending
8. the client reads one message: live / client connected, sender idle
9. the sender picks up the connection: live / client connected, sender idle
10. the sender copies what the client is owed: live / client connected, sender sending
11. the client reads one message: live / client connected, sender idle

## InOrder breaks
The shortest path has 14 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback appends to the ring: live / no client, sender idle
3. a callback fires: live / no client, sender idle
4. the callback appends to the ring: live / no client, sender idle
5. the client connects and asks to resume: live / client connected, sender idle
6. the sender picks up the connection: live / client connected, sender idle
7. the sender copies what the client is owed: live / client connected, sender sending
8. the client disconnects: live / no client, sender sending
9. the client connects and asks to resume: live / client connected, sender sending
10. the client reads one message: live / client connected, sender sending
11. the client reads one message: live / client connected, sender idle
12. the sender picks up the connection: live / client connected, sender idle
13. the sender copies what the client is owed: live / client connected, sender sending
14. the client reads one message: live / client connected, sender sending

## Rules that hold
TypeOK, CallbackNeverBlocks, GapsReported, NoUseAfterFree, NoDeadlock
