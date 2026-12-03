# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 5 states and 5 arrows.

## NoStringAfterRelease breaks
The shortest path has 5 steps:
0. starting / quiet
1. Connect fails: Connect failed / quiet
2. a callback fires: Connect failed / quiet
3. the callback checks it is accepted: Connect failed / a callback is about to copy a string
4. Premiere calls Shutdown: Premiere shut the plugin down / a callback is about to copy a string, strings released
5. the callback copies its string: Premiere shut the plugin down / strings released

## Rules not checked
TypeOK, CallbackNeverBlocks, NoRepeatInConnection, InOrder, GapsReported, NoUseAfterFree, DisconnectReturns, PipeThreadEnds, NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked these rules in every state.
