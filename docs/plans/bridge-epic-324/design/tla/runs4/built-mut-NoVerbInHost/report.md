# Built

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 6 states and 7 arrows.

## OneVerbInHost breaks
The shortest path has 25 steps:
0. starting / quiet
1. Premiere calls Connect: bridge 1: none / quiet
2. start() spawns the pipe thread: bridge 1: started / quiet
3. Connect publishes the bridge in live: bridge 1: live / quiet
4. the pipe thread checks stopping and reads: bridge 1: live / quiet
5. the client sends a request line: bridge 1: live / quiet
6. the pipe thread queues the request: bridge 1: live / quiet
7. Premiere calls Update (live.load): bridge 1: live / quiet
8. Update counts itself in: bridge 1: live / quiet
9. Update reads stopping: bridge 1: live / quiet
10. Update reads queued: bridge 1: live / quiet
11. Update sets verbInHost: bridge 1: live / quiet
12. Update takes the queue: bridge 1: live / quiet
13. Update claims the next job: bridge 1: live / 1 verb(s) in the host
14. the pipe thread's wait ends: bridge 1: live / 1 verb(s) in the host
15. the pipe thread writes the reply: bridge 1: live / 1 verb(s) in the host
16. the pipe thread checks stopping and reads: bridge 1: live / 1 verb(s) in the host
17. the client sends a request line: bridge 1: live / 1 verb(s) in the host
18. the pipe thread queues the request: bridge 1: live / 1 verb(s) in the host
19. Premiere calls Update (live.load): bridge 1: live / 1 verb(s) in the host
20. Update counts itself in: bridge 1: live / 1 verb(s) in the host
21. Update reads stopping: bridge 1: live / 1 verb(s) in the host
22. Update reads queued: bridge 1: live / 1 verb(s) in the host
23. Update sets verbInHost: bridge 1: live / 1 verb(s) in the host
24. Update takes the queue: bridge 1: live / 1 verb(s) in the host
25. Update claims the next job: bridge 1: live / 2 verb(s) in the host

## Rules not checked
TypeOK, NoUseAfterFree, NoStringAfterRelease, TickNeverBlocks, EmptyTickLockFree, QueuedTracksQueue, NoDeadlock, DisconnectEnds, PipeWaitEnds
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
