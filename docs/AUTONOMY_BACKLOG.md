# Athena autonomy backlog

Start with workflows Athena can run locally from information it already has. Add office integrations when their inputs, permissions, and actions are clear.

| Priority | Feature | What Athena would do |
|---|---|---|
| 1 | Morning brief | Build a daily brief before the workday using commitments, the calendar, and active goals. Surface the first actionable task and the next meeting. |
| 2 | Automatic replanning | Watch for calendar changes and deadlines. Recalculate remaining focus blocks and explain what moved. |
| 3 | Waiting-for follow-ups | Identify commitments waiting on someone, ask for the missing owner or date if needed, and draft a follow-up when it becomes due. |
| 4 | Meeting preparation | Prepare a short agenda and open questions from linked commitments. Create a draft list of follow-up tasks from notes the user adds. |
| 5 | Inbox and meeting capture | Suggest commitments, owners, and dates from selected Outlook messages, Teams threads, or meeting notes. Show the source and ask about ambiguous details. |
| 6 | Focus protection | Use the calendar and stated work preferences to propose focus blocks, move flexible internal work around meetings, and defer low-priority alerts. |
| 7 | Recurring routines | Run user-defined weekly reviews, meeting prep, reporting, and recurring task workflows on schedule. Show the next scheduled run and allow pausing. |
| 8 | Contextual memory | Learn preferred focus times, working hours, and reminder timing from explicit feedback and patterns the user confirms. Let the user inspect or correct a remembered preference. |
| 9 | Weekly review | Compare planned and actual work, identify repeated blockers and carryover commitments, and propose next week's priorities. |
| 10 | Action queue and delegation | Let the user decide which local updates Athena can apply automatically. Queue outbound messages and calendar edits for review, with a history of what was proposed and applied. |

The first milestone is a dependable loop that runs the morning brief, replans when an event changes, and surfaces overdue follow-ups. Each workflow should record when it ran and why it acted, preserve edits between runs, and recover cleanly after restarts.
