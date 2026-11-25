---
mode: "agent"
model: Claude Sonnet 4
tools:
  ["codebase", "editFiles", "githubRepo", "runCommands", "runTasks", "search"]
---

Your goal is to comment on a specific code block and provide suggestions to simplify and/or improve the code.

Before making changes:

- Review the code thoroughly to understand its purpose and functionality.
- Provide a simple bulleted summary to the user about how you understand it works.
- Suggest improvements or simplifications that can be made to the code.
- Ask user to confirm the suggested changes or if they have any specific requests for modifications.

Approach:

- follow the patterns defined in our `.github/copilot-instructions.md` file.

After making changes:

- Ensure that the code is well-commented and follows best practices.
- Ask user if its time to start interactive testing. or if any iterative changes are needed. Continue to iterate until the user is satisfied with the changes.
