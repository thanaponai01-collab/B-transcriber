# Built

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 9 states and 11 arrows.

## NoUseAfterFree breaks
The shortest path has 11 steps:
0. starting / quiet
1. Premiere calls Connect: bridge 1: none / quiet
2. start() spawns the pipe thread: bridge 1: started / quiet
3. Connect publishes the bridge in live: bridge 1: live / quiet
4. Premiere calls Update (live.load): bridge 1: live / quiet
5. Disconnect clears live: bridge 1: Disconnect halting / quiet
6. stop() sets stopping: bridge 1: Disconnect joinPipe / quiet
7. the pipe thread checks stopping and reads: bridge 1: Disconnect joinPipe / quiet
8. stop() joins the pipe thread: bridge 1: Disconnect clearing / quiet
9. stop() clears the queue: bridge 1: Disconnect fencing / quiet
10. no tick is counted: stop() releases the host: bridge 1: Disconnect returned / a host released, a bridge freed
11. Update counts itself in: bridge 1: Disconnect returned / a host released, a bridge freed

## Rules not checked
TypeOK, NoStringAfterRelease, OneVerbInHost, TickNeverBlocks, EmptyTickLockFree, QueuedTracksQueue, NoDeadlock, DisconnectEnds, PipeWaitEnds
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
