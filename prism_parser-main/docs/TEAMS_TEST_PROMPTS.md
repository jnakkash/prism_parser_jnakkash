# Teams test prompts

Prompts to send to the Prism Parser bot in Teams (or the Agents Playground) after a release. Items marked ★ are prompts testers struggled with in `user_testing_logs/` (Test Bot.txt and Test Bot2.txt); the note says what went wrong. Typos are kept on purpose because the testers typed them. For automated replays of the full tester logs, use [devTools/playground_replay](../devTools/playground_replay/README.md). Procedure and past evidence: [natural-language validation](../memories/repo/natural-language-validation.md). Release steps: [operations and deployment](../memories/repo/operations.md#redeploy-runbook-for-azweb53i66j2neilcy-proven-2026-11-21).

## What to check on every reply

- Tables arrive as a CSV download link. A table image appears only when the user explicitly asks for a table figure or image (prompts 40 to 46), and the CSV is attached with it.
- Charts show in the chat and the card also offers a PNG download.
- The bot acts on the first clear "confirm" and does not ask twice or show a new "pending review".
- No reply says "Could not complete the request or deliver its results".

## 1. Smoke test (run first)

1. `/help`
2. `list the current prism files`
3. `What plots can you generate` (failed in Teams on the 2026-11-21 deploy while `openai` was missing `httpx`)
4. `what's in the PROG-1 files, counts and problems` (should route to the inventory, not a review)
5. `export chat to html` (should return one downloadable HTML button)

## 2. Tables are CSV downloads

6. `show me the parameter table for ic50`
7. `combine the two PROG-1 files into one table`
8. ★ `show me the parameter table for dtx` (no image: CSV and a short preview)
9. ★ `and formating of nubmers should be rounded to 2 or 3 sig figs` (the chat preview is 3 significant figures; the CSV keeps full precision; for an image see prompt 44)

## 3. Charts show in chat and download as PNG

10. `show me a jitter plot of ic50 by molecule, panel per file, colored by anchor arm`
11. ★ `I want to render the raw and fitted plot overlaid. i also want to make sure we are picking from our dualitas coloring schems.`
12. ★ `show me a parameter jitter plot of ic50 data colored by the molecule . panel per file`
13. ★ `i want a jitter plot, xaxis is molecules y axis is ic50, panels are differnet file names. colors are the molecule anchor arms.` (the x-axis came out continuous and the y-range was huge)
14. ★ `ok lets make a jitter where x axis is dataset y i sestimate.ic50 (as long as its within 100% we).`
15. ★ `ok lets show me a snippet of the vignette of the figures we can make with our data.`
16. ★ `show me the figure please i dont want to ask agin`

## 4. Grouping, derived fields and the confirmation loop

The worst area: testers said the bot was "running in circles".

17. ★ `i want to read through the prism files and the group data rows into columns based on molecule, cell type,readout, donor.`
18. ★ `summairze what groups you made and which ones were left out`
19. ★ `for donors if they do not have a prefix D give them a prefix D also make numbering 5 (zfill 5)`
20. ★ `numeric tokeins DNR04, 251, DNR10 should be treated as derived donor groups. initials are operator s.`
21. ★ `ok now show me all groups you have, and for each group the category and what has been placed in / assigned it. then show me datasets that do not have an assigned group for thata categrory column`
22. ★ `confirm exlcusions`, then `confirm groups.` (testers needed too many steps)
23. ★ `just do it. infer the groups and go.` (the bot should propose sane defaults, then act)
24. ★ `lets do sane defaults you prpose first and we can iterate after`
25. ★ `I just CONFIRMED IT` (no new "pending review")
26. ★ `Grouped output requires confirmed group definitions for this revision. => I thought we just did htis` (the error text testers quoted back)
27. ★ `I also want to create 3 more columns from the molecule for plotting such that we show: high, medium, low, n/a, and then anchor arm, paired arm for the bispecific ones. what would those look like`

## 5. One long table

28. ★ `when i ask you to show me this information I need what the table will look like in a long format: row, x data, y data, sample/group columns`
29. ★ `now i said show me eeverything as one table its to hard to look row to row`
30. ★ `ok lets make a large long table then combinian all data into the uniform dataset.`
31. ★ `i thought you have a pandas dataframe tool, do you not have that?`
32. ★ `can you just show me the dataframe`

## 6. Questions about the tool itself

33. ★ `did you use the function in our code bse for this? if so what was that command?`
34. ★ `these fucntions are in the prism_parser repo? or are you making some custom outside feature?`
35. ★ `does this send data anywhere to then be plotted and or generated`

## 7. Error and edge cases

36. ★ `for File_B.prism, show me what the data is instide that we can plot with` (a loose file name should resolve to the real file)
37. `show me the VENDOR-W QC file`
38. ★ `I needed to call several tools but hit the limit. Please try a more specific request. => what tools did you call?` (the tool-limit message should no longer appear)
39. `what is the IC50 for CTLA4 in the OPJ file` (labels with a trailing space used to miss)

## 8. ICx/ECx batches, any-column charts, wider curves, table images (release 0.2 follow-up)

Replays of the 2026-11-22 chat, where the bot said it could not.

40. ★ `give me IC10, IC20, IC30 and IC90 on all the samples` (one `build_ecx_table` call: a CSV with `extrapolated` and a preview; IC10 means 10% inhibition)
41. ★ `jitter of ic10, x is molecule, colored by donor` (`plot_table`, source ecx, filter level IC10, one figure within two tool calls)
42. ★ `can you run pandas and seaborn on that csv and make a jitter of the ic90s` (no code runs; `plot_table` makes the chart)
43. ★ `extend the fit curves past the min and max x` (`plot_data_table` with `x_padding_pct=100`: dotted extensions and an "extrapolation" warning)
44. ★ `show that as a fancy table figure with 3 sig figs` (an image plus the full-precision CSV)
45. `same table figure with 2 sig figs` (digits 2)
46. `show me the parameter table` straight after prompt 44 (CSV only, no image)

