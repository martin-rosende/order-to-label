# How we work

One issue, one branch, one pull request.

1. **Issue.** Martin sets the goal and the limits: what may change, and which decisions are his. Write it as an issue.
2. **Show the problem.** For a bug, write a test that fails first. For a feature, write the test that says it works.
3. **Build.** Make the smallest change that passes. Unrelated fixes get their own issue.
4. **Review.** A separate session, which did not write the code, reviews the diff. A change to labels, payments, addresses or keys also gets a review from Codex.
5. **Merge.** Only when CI is green on the last commit and the review covers it. A new commit needs both again. Martin merges.

## Rules

- Run the tests with `python3 -m unittest`. They use no network.
- Python standard library only, 3.9 or newer.
- Never create a real Correos label or change a real Shopify order. Use `--demo` or the fakes in `app/demo.py`.
- Test data is invented. No customer data, keys or `.env` files in git.
- Do not split a change or add empty commits to raise the contribution count.
