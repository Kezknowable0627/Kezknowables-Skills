# Learn for Fun

[简体中文](README.md) · **English**

Learn for Fun is an AI coaching skill for learning by doing. Bring a question, a rough draft, or something you want to do on your own. The coach starts with what you already know, gives you a small change to try, and uses the result to plan your next step.

## Try it in a chat

Once the skill is installed, type `$learn-for-fun` followed by what you want to try. Here are three ways to start.

| Where you are | A prompt you can use |
| --- | --- |
| Curious, still exploring | `$learn-for-fun I'm curious about history. How did travelers find their way around in ancient times? Give me two ways to explore that right now.` |
| Five minutes to practice | `$learn-for-fun Help me practice English. A friend wants to have dinner on Friday, but I'd like to suggest Saturday. Send me an invitation, wait for my reply, then help me improve one thing.` |
| Ready for a longer project | `$learn-for-fun I can get AI to build a web page, but I don't know how to check its work. I want to learn to test a simple expense tracker myself. Map out the essentials and let me try the first step today.` |

If you just need a quick answer or want the AI to complete a task for you, ask as usual. Those requests don't start a lesson or create a learning record.

## What a session looks like

Here's a sample exchange starting with a draft you already have.

> **You** — $learn-for-fun I want to open my podcast with a line that makes people curious. Here's my draft. “Last weekend I went home to clean out my old room.” Give me one hint and let me write it myself.
>
> **Coach** — What did you find in that room that you thought you'd lost years ago?
>
> **You** — Last weekend I found a key at the bottom of my old closet. The door it opened was torn out ten years ago.
>
> **Coach** — When I heard “ten years ago,” I wanted to know who kept the key and why. You turned a routine chore into a question worth following. Next time, try putting two facts side by side that seem hard to reconcile.

Once you've chosen a goal, the coach records your draft, where you got stuck, and the hint you received. You can stop here. In a new chat with access to the same records, try this prompt.

> $learn-for-fun Let's pick up my podcast opening. Show me my first draft and your hint. I'd like to try another version on my own.

## How the plan changes as you learn

- **Still exploring?** The coach offers two or three concrete situations or a short sample. You choose a direction before the coach creates a record.
- **Have a specific goal?** You get material to work with and a decision to make. For a larger project, the coach maps the core skills, prerequisites, related areas, common pitfalls, and possible extensions. You'll see what to practice today and when the rest might matter.
- **Already practicing?** Skip what you can do independently. If you get stuck, try a smaller step or a different example. A tiring day changes the pace for that session. Interests and preferences you explicitly share stay with the topic.
- **Changing direction or raising the bar?** The coach updates the plan and checks your earlier work against the new standard. You only practice what remains. A passing question won't change your goal.
- **Reached your goal?** The coach highlights a technique you can reuse, generates a progress dashboard, and offers one to three related directions. You choose whether to continue. If you struggle with a skill later, the record keeps both the original achievement and the new difficulty.

### Reading your progress

If you can do two of three skills independently, the dashboard shows **2/3**. The overall goal has its own criteria. If you set out to follow a demonstration, doing so successfully can meet that goal. You can raise the standard when you're ready to try it alone.

For hands-on goals, describe what you observed after trying the action. The coach records predictions separately from observations. The scripts check that the required details are present. They can't verify actions on your device independently, so the assessment depends on what you report and how the coach records it.

## Installation and requirements

1. Unzip the package and place the entire `learn-for-fun` folder in your client's skills directory. For the Codex setup used here, the entry file is `~/.agents/skills/learn-for-fun/SKILL.md`. Skip this step if the skill is already available.
2. In a new chat, select **Learn for Fun** or type `$learn-for-fun` followed by your goal.
3. Local records and HTML dashboards require a client that can run Python 3 and write to the records directory. The scripts use only the Python standard library. When planning a broader course, the coach checks relevant sources online and flags claims it can't verify if access is limited.

**Chat-only sessions work too.** If the coach can't save your progress, it gives you a summary when you stop. Copy it into your next chat to bring back your goal, what you did, what you learned, what you set aside, and what to try next.

**Language support.** You can ask the coach to work with you in English. The built-in dashboard labels, generated record headings, and command-line messages are currently in Chinese.

## Local records and dashboards

Each topic lives in `~/.learn-for-fun/topics/<slug>/` by default. If you set `LEARN_FOR_FUN_HOME`, its absolute path replaces `~/.learn-for-fun`. Use the same location across sessions.

| File | What it contains |
| --- | --- |
| `state.json` | The full topic record the coach reads when you return |
| `roadmap.md` | Your current goal, learning path, and topics set aside for later |
| `progress.md` | Practice attempts, visible results, and sticking points |
| `dashboard.html` | An offline snapshot generated on request. Ask the coach to refresh it for the latest progress. |

Your records live separately from the skill. Back up the entire topic folder. A dashboard or session summary may include your original work or personal preferences, so check it before sharing.

### Optional terminal commands

You can ask the coach to look up your progress. To check it yourself, run these commands in a shell. Adjust the first line if you installed the skill elsewhere.

```sh
skill_dir="$HOME/.agents/skills/learn-for-fun"
store="$skill_dir/scripts/learning_store.py"
python3 -B "$store" list
```

Find your topic identifier in the first column. Replace `podcast` with that identifier and use the same shell to view progress, print a session summary, or refresh the dashboard.

```sh
topic="podcast"
python3 -B "$store" show --slug "$topic"
python3 -B "$store" export-digest --slug "$topic"
python3 -B "$skill_dir/scripts/render_dashboard.py" --slug "$topic"
```

If a topic is missing in a new chat, check the records directory first. If your records are in an older location, give the coach the old directory and topic identifier. The `import-topic` command copies that topic, leaves the original intact, and stops if the destination already has the same identifier.

## Further reading

The following guides are in Chinese.

[Coaching instructions](SKILL.md) · [Choosing a goal and mapping the field](references/discovery-and-mapping.md) · [Practice and feedback](references/practice-and-feedback.md) · [Next steps and resuming a session](references/radiation-and-continuity.md)
