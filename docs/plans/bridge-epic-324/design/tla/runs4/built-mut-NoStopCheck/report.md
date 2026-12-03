# Built

TLC reached 546,943 states, more than the chart budget of 500, so the chart draws only the bug paths: 6 states and 10 arrows.

## DisconnectEnds breaks
TLC's counterexample is in tlc-DisconnectEnds.out. It has 15 steps:
0. starting / quiet
1. Premiere calls Update (live.load): starting / quiet
2. Premiere calls Update (live.load): starting / quiet
3. Premiere calls Connect: bridge 1: none / quiet
4. start() spawns the pipe thread: bridge 1: started / quiet
5. Premiere calls Update (live.load): bridge 1: started / quiet
6. the pipe thread checks stopping and reads: bridge 1: started / quiet
7. the client sends a request line: bridge 1: started / quiet
8. Connect publishes the bridge in live: bridge 1: live / quiet
9. the pipe thread queues the request: bridge 1: live / quiet
10. Disconnect clears live: bridge 1: Disconnect halting / quiet
11. the pipe thread's wait ends: bridge 1: Disconnect halting / quiet
12. the pipe thread writes the reply: bridge 1: Disconnect halting / quiet
13. stop() sets stopping: bridge 1: Disconnect joinPipe / quiet
14. the pipe thread checks stopping and reads: bridge 1: Disconnect joinPipe / quiet
15. the client sends bytes with no newline: bridge 1: Disconnect joinPipe / quiet
The run stays in "bridge 1: Disconnect joinPipe / quiet" forever.

## Rules that hold
TypeOK, NoUseAfterFree, NoStringAfterRelease, OneVerbInHost, TickNeverBlocks, EmptyTickLockFree, QueuedTracksQueue, NoDeadlock, PipeWaitEnds
