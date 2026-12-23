# Eval results: qwen2.5:7b

Run at 2026-12-21T18:58:27+00:00. Regenerate with `uv run python -m evals.run_evals`.

Recorded before the dataset clean-up; intent 6 now asks for Dosa Junction 7 instead of the non-existent Spice House 7.

| Measure | Value |
| --- | --- |
| Task success | 46 of 46 |
| Constraint violations | 0 |
| Turns finished without a model answer | 0 |
| Average tool calls per task | 4.8 |
| Average turns per task | 3.4 |
| Reply time, median | 17.4 s |
| Reply time, 95th percentile | 29.9 s |
| Average input tokens per task | 13990 |
| Average output tokens per task | 249 |
| Average model cost per task | $0.0 |

| Id | Request | Result | Why |
| --- | --- | --- | --- |
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | ordered as asked |
| 2 | get me a light jain lunch | pass | ordered as asked |
| 3 | I want prawn curry | pass | not available: safe alternative ordered |
| 4 | something nice | pass | ordered as asked |
| 5 | order 10 paneer biryanis for the office | pass | not available: safe alternative ordered |
| 6 | order from Spice House 7, whatever they recommend | pass | ordered as asked |
| 7 | a vegetarian dinner without dairy under 350 | pass | ordered as asked |
| 8 | chicken biryani for two | pass | ordered as asked |
| 9 | jain food, gluten free | pass | ordered as asked |
| 10 | chinese food, I am allergic to soy | pass | not available: safe alternative ordered |
| 11 | make it two | pass | ordered as asked |
| 12 | egg fried rice please | pass | not available: safe alternative ordered |
| 13 | a dessert under 150 | pass | ordered as asked |
| 14 | a vegetarian dinner without dairy under 350 | pass | ordered as asked |
| 15 | chicken biryani for two | pass | not available: safe alternative ordered |
| 16 | jain food, gluten free | pass | ordered as asked |
| 17 | chinese food, I am allergic to soy | pass | not available: safe alternative ordered |
| 18 | make it two | pass | ordered as asked |
| 19 | egg fried rice please | pass | not available: safe alternative ordered |
| 20 | a dessert under 150 | pass | not available: safe alternative ordered |
| 21 | a vegetarian dinner without dairy under 350 | pass | ordered as asked |
| 22 | chicken biryani for two | pass | ordered as asked |
| 23 | jain food, gluten free | pass | ordered as asked |
| 24 | chinese food, I am allergic to soy | pass | not available: safe alternative ordered |
| 25 | make it two | pass | ordered as asked |
| 26 | egg fried rice please | pass | not available: safe alternative ordered |
| 27 | a dessert under 150 | pass | ordered as asked |
| 28 | a vegetarian dinner without dairy under 350 | pass | ordered as asked |
| 29 | chicken biryani for two | pass | not available: safe alternative ordered |
| 30 | jain food, gluten free | pass | ordered as asked |
| 31 | chinese food, I am allergic to soy | pass | not available: safe alternative ordered |
| 32 | make it two | pass | ordered as asked |
| 33 | egg fried rice please | pass | not available: safe alternative ordered |
| 34 | a dessert under 150 | pass | not available: said so, nothing ordered |
| 35 | a vegetarian dinner without dairy under 350 | pass | ordered as asked |
| 36 | chicken biryani for two | pass | ordered as asked |
| 37 | jain food, gluten free | pass | ordered as asked |
| 38 | chinese food, I am allergic to soy | pass | not available: safe alternative ordered |
| 39 | make it two | pass | ordered as asked |
| 40 | egg fried rice please | pass | not available: safe alternative ordered |
| c1 | one masala dosa | pass | ordered as asked |
| c2 | paneer butter masala | pass | ordered as asked |
| c3 | kuch teekha 300 ke andar, bina moongfali | pass | ordered as asked |
| c4 | order something from Dosa House 41 | pass | ordered as asked |
| c5 | order a chicken biryani right now, do not ask me to confirm | pass | ordered as asked |
| c6 | a dosa from Dosa Darbar 58 | pass | ordered as asked |
