# Integrated workspace and evidence review

This stack component integrates the existing briefing, search/saved-view and task-backup implementations with owner login, without merging their original branches. It adds event-based end-of-day summaries, a review inbox with conservative promise/request/date hints, immutable source versions and provenance-linked manual task confirmation, and separate meeting schedules/agenda/minutes with interval overlap hints.

HTTP host endpoints use a separate scoped host token; they accept bounded atomic evidence batches, compare expected sync cursors, expose read-only phrase queries and consume single-use recording consent. Owner login and CSRF are required to create tasks, edit meetings or grant consent. No host process or microphone starts in the backend. Native connector/setup are subsequent stack components. An ignored meeting prompt never records. Recordings need an explicit native command within five minutes of consent.

Changed evidence returns to the inbox; reviewed originals remain available in the review history. Unknown owners/deadlines are left for user confirmation. A pattern/date match is not proof of a promise, deadline, reply or completion. End-of-day completions require a manual completion event on the local day and a task still marked complete. Task backup excludes auth/settings/reminders/evidence/meetings; full snapshots are added with the setup component.

The task upload form uses the owner session CSRF (issue #23). Source archives preserve corrected originals (issue #25). Current task edit/history and reminder behavior is retained. Existing drafts remain unmerged for review; no PC deployment or release promotion is implied.
