# Would a Xonsh LoRA help Clanker without hurting Python?

Run the same base model with its adapter disabled and enabled. Keep the shell tool, prompts, sampling settings, and task inputs identical. Record the base checkpoint and adapter revision. Include a Python-only tool arm if we want to measure the cost of mixing Python and shell syntax separately from the effect of training.

Use the nsfull replay to check the harness. Build the scored set from fresh tasks held out by task and repo before training. Include tasks that need live aliases and shell state, tasks that pass multiline text between Python and external commands, and ordinary Python tasks. Include retries after genuine parser errors. Use synthetic fixtures for training and evaluation.

For the commit case, start with a known subject and body. Capture Git's argv or inspect the resulting message in a disposable repository. Score first-call parsing, preservation of the subject and body, and recovery on the next call separately. Record other tool choices. A one-line subject can parse perfectly while losing the requested text.

Compare paired outcomes for mixed Xonsh, shell-dependent tasks and plain Python separately. Decide the acceptable Python regression before running the comparison. If the adapter helps, it can be selected for Clanker sessions while the base model remains available for Python work.
