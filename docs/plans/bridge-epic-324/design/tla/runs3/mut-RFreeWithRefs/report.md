# RFreeWithRefs

TLC reached 8,842 states, more than the chart budget of 500, so the chart draws only the bug paths: 4 states and 6 arrows.

## NoUseAfterFree breaks
The shortest path has 6 steps:
0. live / no client, sender idle
1. a callback fires: live / no client, sender idle
2. Premiere calls Disconnect: shutting down / no client, sender idle
3. the sender thread exits: shutting down / no client, sender exited
4. Disconnect joins the sender: shutting down / no client, sender exited
5. the ring is freed: freed / no client, sender exited
6. the callback appends to the ring: freed / no client, sender exited

## Rules that hold
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoDeadlock
