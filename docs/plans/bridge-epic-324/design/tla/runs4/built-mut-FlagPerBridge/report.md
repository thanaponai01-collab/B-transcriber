# Built

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 14 states and 18 arrows.

## OneVerbInHost breaks
The shortest path has 33 steps:
0. starting / quiet
1. Premiere calls Connect: bridge 1: none / quiet
2. start() spawns the pipe thread: bridge 1: started / quiet
3. Connect publishes the bridge in live: bridge 1: live / quiet
4. the pipe thread checks stopping and reads: bridge 1: live / quiet
5. the client sends a request line: bridge 1: live / quiet
6. the pipe thread queues the request: bridge 1: live / quiet
7. Premiere calls Update (live.load): bridge 1: live / quiet
8. Disconnect clears live: bridge 1: Disconnect halting / quiet
9. Update counts itself in: bridge 1: Disconnect halting / quiet
10. Update reads stopping: bridge 1: Disconnect halting / quiet
11. stop() sets stopping: bridge 1: Disconnect joinPipe / quiet
12. Update reads queued: bridge 1: Disconnect joinPipe / quiet
13. Update sets verbInHost: bridge 1: Disconnect joinPipe / quiet
14. Update takes the queue: bridge 1: Disconnect joinPipe / quiet
15. Update claims the next job: bridge 1: Disconnect joinPipe / 1 verb(s) in the host
16. the pipe thread's wait ends: bridge 1: Disconnect joinPipe / 1 verb(s) in the host
17. the pipe thread writes the reply: bridge 1: Disconnect joinPipe / 1 verb(s) in the host
18. stop() joins the pipe thread: bridge 1: Disconnect clearing / 1 verb(s) in the host
19. stop() clears the queue: bridge 1: Disconnect fencing / 1 verb(s) in the host
20. the 1 s tick fence times out: bridge 1: Disconnect returned / 1 verb(s) in the host, fence timed out
21. Premiere calls Connect: bridge 2: none / 1 verb(s) in the host, fence timed out
22. start() spawns the pipe thread: bridge 2: started / 1 verb(s) in the host, fence timed out
23. Connect publishes the bridge in live: bridge 2: live / 1 verb(s) in the host, fence timed out
24. the pipe thread checks stopping and reads: bridge 2: live / 1 verb(s) in the host, fence timed out
25. the client sends a request line: bridge 2: live / 1 verb(s) in the host, fence timed out
26. the pipe thread queues the request: bridge 2: live / 1 verb(s) in the host, fence timed out
27. Premiere calls Update (live.load): bridge 2: live / 1 verb(s) in the host, fence timed out
28. Update counts itself in: bridge 2: live / 1 verb(s) in the host, fence timed out
29. Update reads stopping: bridge 2: live / 1 verb(s) in the host, fence timed out
30. Update reads queued: bridge 2: live / 1 verb(s) in the host, fence timed out
31. Update sets verbInHost: bridge 2: live / 1 verb(s) in the host, fence timed out
32. Update takes the queue: bridge 2: live / 1 verb(s) in the host, fence timed out
33. Update claims the next job: bridge 2: live / 2 verb(s) in the host, fence timed out

## Rules not checked
TypeOK, NoUseAfterFree, NoStringAfterRelease, TickNeverBlocks, EmptyTickLockFree, QueuedTracksQueue, NoDeadlock, DisconnectEnds, PipeWaitEnds
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
