# Built

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 4 states and 4 arrows.

## QueuedTracksQueue breaks
The shortest path has 18 steps:
0. starting / quiet
1. Premiere calls Connect: bridge 1: none / quiet
2. start() spawns the pipe thread: bridge 1: started / quiet
3. Connect publishes the bridge in live: bridge 1: live / quiet
4. the pipe thread checks stopping and reads: bridge 1: live / quiet
5. the client sends a request line: bridge 1: live / quiet
6. the pipe thread queues the request: bridge 1: live / quiet
7. the pipe thread's wait ends: bridge 1: live / quiet
8. the pipe thread writes the reply: bridge 1: live / quiet
9. the pipe thread checks stopping and reads: bridge 1: live / quiet
10. the client sends a request line: bridge 1: live / quiet
11. Premiere calls Update (live.load): bridge 1: live / quiet
12. Update counts itself in: bridge 1: live / quiet
13. Update reads stopping: bridge 1: live / quiet
14. Update reads queued: bridge 1: live / quiet
15. Update sets verbInHost: bridge 1: live / quiet
16. Update takes the queue: bridge 1: live / quiet
17. the pipe thread queues the request: bridge 1: live / quiet
18. Update clears queued: bridge 1: live / quiet

## Rules not checked
TypeOK, NoUseAfterFree, NoStringAfterRelease, OneVerbInHost, TickNeverBlocks, EmptyTickLockFree, NoDeadlock, DisconnectEnds, PipeWaitEnds
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
