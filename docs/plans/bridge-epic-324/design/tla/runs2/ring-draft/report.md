# EventRing

TLC reached 34,192 states, more than the chart budget of 500, so the chart draws only the bug paths: 7 states and 13 arrows.

## NoUseAfterFree breaks
The shortest path has 6 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. Premiere calls Disconnect: shutting down / no client, sender idle
3. the sender thread exits: shutting down / no client, sender exited
4. Disconnect joins the sender: shutting down / no client, sender exited
5. the ring is freed: freed / no client, sender exited
6. the callback takes a seq: freed / no client, sender exited

## CallbackNeverBlocks breaks
The shortest path has 8 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback takes a seq: live / no client, sender idle
3. the callback appends to the ring: live / no client, sender idle
4. a callback fires: live / no client, sender idle
5. the callback takes a seq: live / no client, sender idle
6. the client connects and asks to resume: live / client connected, sender idle
7. the sender picks up the connection: live / client connected, sender idle
8. the sender copies what the client is owed: live / client connected, sender sending

## GapsReported breaks
The shortest path has 9 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback takes a seq: live / no client, sender idle
3. a callback fires: live / no client, sender idle
4. the callback takes a seq: live / no client, sender idle
5. the callback appends to the ring: live / no client, sender idle
6. the client connects and asks to resume: live / client connected, sender idle
7. the sender picks up the connection: live / client connected, sender idle
8. the sender copies what the client is owed: live / client connected, sender sending
9. the client reads one message: live / client connected, sender idle

## InOrder breaks
The shortest path has 11 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback takes a seq: live / no client, sender idle
3. a callback fires: live / no client, sender idle
4. the callback takes a seq: live / no client, sender idle
5. the callback appends to the ring: live / no client, sender idle
6. the callback appends to the ring: live / no client, sender idle
7. the client connects and asks to resume: live / client connected, sender idle
8. the sender picks up the connection: live / client connected, sender idle
9. the sender copies what the client is owed: live / client connected, sender sending
10. the client reads one message: live / client connected, sender sending
11. the client reads one message: live / client connected, sender idle

## NoRepeatInConnection breaks
The shortest path has 12 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. the callback takes a seq: live / no client, sender idle
3. the callback appends to the ring: live / no client, sender idle
4. the client connects and asks to resume: live / client connected, sender idle
5. the sender picks up the connection: live / client connected, sender idle
6. the sender copies what the client is owed: live / client connected, sender sending
7. the client disconnects: live / no client, sender sending
8. the client connects and asks to resume: live / client connected, sender sending
9. the client reads one message: live / client connected, sender idle
10. the sender picks up the connection: live / client connected, sender idle
11. the sender copies what the client is owed: live / client connected, sender sending
12. the client reads one message: live / client connected, sender idle

## Rules that hold
TypeOK, NoDeadlock
