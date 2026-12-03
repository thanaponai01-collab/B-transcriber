# Merged

TLC reached more states than the chart budget of 500, so the chart draws only the bug paths: 3 states and 5 arrows.

## DropNotEarly breaks
The shortest path has 16 steps:
0. starting / quiet
1. the sender and pipe threads start: starting / quiet
2. callbacks are accepted: live / quiet
3. a callback fires: live / quiet
4. the callback checks it is accepted: live / a callback is about to copy a string
5. the callback copies its string: live / quiet
6. the callback claims a slot or drops the event: live / quiet
7. the callback publishes its slot: live / quiet
8. a callback fires: live / quiet
9. the callback checks it is accepted: live / a callback is about to copy a string
10. the callback copies its string: live / quiet
11. the callback claims a slot or drops the event: live / quiet
12. a callback fires: live / quiet
13. the callback checks it is accepted: live / a callback is about to copy a string
14. the callback copies its string: live / quiet
15. the callback claims a slot or drops the event: live / quiet
16. the sender stamps the next event: live / quiet

## Rules not checked
NoDeadlock
After the first break, each TLC run stops at 100,000 distinct states. A run reached that bound before it checked this rule in every state.
