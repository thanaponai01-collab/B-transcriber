# Built

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 4 states and 4 arrows.

## EmptyTickLockFree breaks
The shortest path has 9 steps:
0. starting / quiet
1. Premiere calls Connect: bridge 1: none / quiet
2. start() spawns the pipe thread: bridge 1: started / quiet
3. Connect publishes the bridge in live: bridge 1: live / quiet
4. Premiere calls Update (live.load): bridge 1: live / quiet
5. Update counts itself in: bridge 1: live / quiet
6. Update reads stopping: bridge 1: live / quiet
7. Update reads queued: bridge 1: live / quiet
8. Update sets verbInHost: bridge 1: live / quiet
9. Update takes the queue: bridge 1: live / quiet

## Rules not checked
TypeOK, NoUseAfterFree, NoStringAfterRelease, OneVerbInHost, TickNeverBlocks, QueuedTracksQueue, NoDeadlock, DisconnectEnds, PipeWaitEnds
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
