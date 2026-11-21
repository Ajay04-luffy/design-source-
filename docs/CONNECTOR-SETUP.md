# Using the PCB review tools from your own Claude

The review assistant doesn't have its own chat. Instead, you add it to **your own Claude** as a *connector*. Claude can then look things up in the board design for you: parts, nets, checks, datasheets and test results. Every answer says where each fact came from.

The setup takes about five minutes and only needs to be done once.

## What you need

1. **Your personal access key** (a "token"). It looks like `pcbr_` followed by about 43 letters and numbers. The board owner gives it to you.
   - Keep it private, like a password. Anyone who has it can read the design.
   - If you think someone else has seen it, tell the owner. They can switch it off and give you a new one.
2. **Claude** on the web (claude.ai) or in the Claude desktop app, signed in with your own account.

## Step 1: add the connector

1. In Claude, open **Settings**, then **Connectors**.
2. Choose **Add custom connector**.
   - If you don't see this option, your Claude plan or app version may not offer custom connectors yet. Tell the owner.
3. Fill in:
   - **Name:** `PCB Review`
   - **URL:** `https://review.zdime.in/mcp`
4. If Claude asks how to sign in, choose the option **without** sign-in (it may be called "No sign in" or "None").
5. Find the **Request headers** section (it may be under advanced settings) and add one header:
   - **Header name:** `Authorization`
   - **Value:** the word `Bearer`, **one space**, then your key. For example:
     `Bearer pcbr_AbC123...`
6. Save.

> Claude may not let you change a connector's headers after it is saved. If you typed something wrong, remove the connector and add it again.

## Step 2: try it

1. Start a **new chat**.
2. Make sure the **PCB Review** connector is switched on for that chat. You'll find it in the chat's tools or connectors menu.
3. Ask:

   **Give me the design overview**

Claude should reply with the board summary: 1,179 parts, 12 functional blocks, open findings and check totals. It should also give you a link to the review app.

## What to ask

Plain questions work. For example:

- "What does U10 do, and what feeds it?"
- "What is on the CM5_3V3 net?"
- "Show me check CM5-09 and the evidence for it."
- "Which checks in the safety block still need review?"
- "How is the heater connected to the MCU?"
- "What does the TPS54560 datasheet say about its input voltage?"
- "Trace the connection from U10 to the USB-C connector J54."

You can also **paste a screenshot** of part of the schematic. Claude reads the part numbers and labels from it and looks them up. (Matching images to the design improves in a later phase.)

## How to read the answers

Each fact in an answer should carry one of these labels:

| Label | Meaning |
|---|---|
| **TOOL-VERIFIED** | Came from a program that reads the design files or runs a check (netlist, ERC, DRC). It has a run ID. |
| **DATASHEET-CITED** | Quoted from a document, with file and page. "Series match" means the datasheet covers the part's family, not the exact part number, so treat exact ratings with care. |
| **AI reasoning** | Claude's own inference. Useful, but nothing has checked it. It never counts as a pass. |

Some other things you may see:

- **Needs review** means no automatic verdict exists yet. A person (you) decides.
- **Blocked** means data is missing. For example, impedance can't be checked until the board's layer stackup is known.
- **No datasheet is loaded** or **image-only datasheet**: there is nothing to quote, so Claude should say so rather than guess.

Each answer includes a link that opens the **review app** with the parts highlighted. You can accept, reject or comment on findings there. **The review app is the official record, not the chat.**

## The review app

- Address: `https://review.zdime.in`
- It needs a separate name and password, which you get from the owner.
- It shows the findings, the live schematic and board viewer, and the status of all 111 checks.

## If something goes wrong

| What you see | What to do |
|---|---|
| "Unauthorized", "401" or "invalid token" | The header must be exactly `Authorization` with the value `Bearer <your key>`: one space, no quotes. Remove the connector and add it again. |
| "Too many failed attempts" or "429" | Several wrong keys were tried from the same network. Wait 15 minutes, then check your key. |
| Claude says it has no PCB tools | Switch the PCB Review connector on in that chat's tools menu, or start a new chat. |
| "Couldn't reach the server" | The app may be offline, for example while the owner's computer is restarting. Try again later, or tell the owner. |
| You work in a shared Claude Team workspace | Add the connector yourself with **your own key**, so your decisions are recorded under your name. |

## For the owner

Run these on the machine that runs the app:

```sh
docker compose exec api python -m app.cli token create professor   # prints the key once
docker compose exec api python -m app.cli token revoke professor    # switch the key off
docker compose exec api python -m app.cli token list
docker compose exec api python -m app.cli user create professor     # review-app password
docker compose exec api python -m app.cli audit 50                  # last 50 tool calls, by user
```

Hand the key over privately, for example in person or through a password manager's share feature, not in a plain email.
