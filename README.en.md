<p align="center"><img src="./.claude-plugin/icon.png" width="120" alt="A white rabbit with a red pencil behind its ear"></p>

<h1 align="center">L'équipe</h1>

<p align="center"><b>17 French-language Claude Code skills for freelancers and job seekers.</b><br>Every number, date and memory needs a source. Nothing is ever sent for you.</p>

[Français](./README.md)

You type "fais la propale pour la boulangerie". Claude reads the call transcript, quotes the client word for word, takes the price from your own price list, builds a PDF ready to sign and the email that goes with it. If you never set a price, it shows you a calculation and waits for your yes.

The skills and their output are in French.

## Install

In Claude Code:

```
/plugin marketplace add Zlarien/equipe-claude-code
/plugin install equipe@buildaitoday
```

Python 3.9 or later, and Chrome or Edge for images and PDFs. No key, no account, no server, no package to install.

## What it covers

| Need | Skills |
|---|---|
| Finding clients | prospecting from the official company register, discovery calls, proposals, follow-ups |
| Publishing | news with open, dated sources, post ideas, LinkedIn posts, proofreading, carousels, comments, weekly plan |
| Getting organised | plan for the next 15 minutes, deadlines and calendar file, folder audit |
| Finding an internship or a job | sorting offers, letters, resumes, interview prep |

## How the proof works

Each text keeps its evidence below a marker, outside of what you copy: the exact phrase, and the file and line it comes from. A Python script opens that line and compares. A number without a source, a first-person memory without a source, a quote the client never said or a price missing from the list is refused, and the agent starts again.

The script checks that a source exists and contains that number. It does not check that the source is right.

## Is it better than Claude alone?

Thirty-four realistic requests, each with its files and traps, played by the same model (Sonnet) with and without the plugin, then graded by tests and by a judge that does not know which copy is which. Run of 26 December 2026:

| | With the plugin | Claude alone |
|---|---|---|
| Serious mistakes avoided (made-up price, wrong date, leaked confidence) | **123 of 126** | 107 of 126 |
| Cases with no serious mistake | **31 of 34** | 19 of 34 |
| Quality criteria met | **281 of 288** | 237 of 288 |
| Copy the judge preferred | 25 cases | 9 cases |
| Average cost, at list price | $0.21 | $0.11 |

Claude alone already writes well, twice as fast and at half the cost. The plugin is worth it where a mistake would cost you a client. Read with care: one run per case, cases written by the plugin's author, and a judge whose preference was only 16 to 15 in the previous run. Details, failures and limits in [evals/RESULTATS.md](./evals/RESULTATS.md) (French).

## Under the hood

`skills/` holds one folder per agent. `moteur/` holds the guardrails, in standard-library Python, with 999 tests that never touch the network. Three commands go online, only when you ask for that kind of work: news pages, the public company register, public job boards. Claude also opens a page when a task needs it, such as a company's website. Social networks are never opened automatically.

Code and skills were written with Claude Code. MIT license; the fonts keep theirs (SIL Open Font License).
