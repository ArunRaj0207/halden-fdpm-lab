# LLMs for Halden's CIO, in five sentences

1. **A large language model predicts the next word, one word at a time, from patterns in text, so it writes fluently whether or not it is right**; that is why every coverage decision in the pilot cites the policy clause it relied on, and an agent approves it.
2. **It has no memory between calls**, so each ticket must be sent with the policy text it needs; we retrieve the right clauses for that ticket's date and region instead of hoping the model remembers them.
3. **Cost grows with the amount of text sent and received**, so long notes, extra documents and code-switched Hinglish (which uses more tokens) raise the price per ticket; we set a budget per ticket and measure it.
4. **It does what text tells it to, including text inside a technician's note**, so the rules that matter, such as "out of warranty is never covered", are enforced in code after the model answers, not left to the model.
5. **The same question can get different answers**, so nothing ships on a demo alone; a fixed set of hand-checked tickets is re-run before every change, and the pilot goes live only if it passes.
