# Start here: ChatGPT Project and Codex

## ChatGPT Project (planning)

Create a private ChatGPT Project called **DocFlow AI**. In its Project settings, paste the separate DocFlow Project Instructions Markdown. Add the separate DocFlow Project Sources Markdown under Sources. You do not need to upload each repository file separately. Use this Project for product decisions, milestone planning, and PR review.

## GitHub and Codex (implementation)

1. Create an empty private repository, e.g. docflow-ai.
2. Extract the starter ZIP and put its contents at the repository root. Commit the files, including the hidden .github directory. Do not create a repository inside a nested starter folder accidentally.
3. Open the repository in Codex web and launch the first task using [CODEX-FIRST-TASK.md](CODEX-FIRST-TASK.md). Keep the starter docs on the base branch before asking Codex to use them.
4. Review the diff, test output, and updated STATUS before accepting the task. Commit or merge only after review. Refresh the Project Sources snapshot after substantial milestones if you use the Project for planning.

The Git repo is authoritative for current implementation and progress; the ChatGPT Project source is a snapshot, not an automatically synced repo. No repository, Project, or deployment is created by extracting this starter.

Official guides: [ChatGPT Projects](https://help.openai.com/en/articles/10169521-projects-in-chatgpt) · [Codex repository workflows](https://developers.openai.com/cookbook/examples/codex/iterating-development-workflows-with-codex)
