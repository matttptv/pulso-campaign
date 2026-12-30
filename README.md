# Pulso

Survey campaigns for staff or clients, with a results page that tells real differences from chance.

**[Open the live demo](https://pulso-surveys.onrender.com)** and create an account, or try it without one. The email can be made up. You become the administrator of your own fictional company, where you can create a campaign, answer it, read the results and add colleagues. It runs on a free server that sleeps when nobody is using it, so the first visit can take about a minute.

![Results page](docs/images/results.jpg)

You write the questions, choose the groups, and each person gets an email with their own link. When the campaign closes, Pulso shows the score with its margin of error, points out a group only when the evidence supports it, and hides any result that could identify someone.

## Where it comes from

During my internship, my manager asked me to build a system to send surveys to staff and clients and collect their answers. I built the first version on my own with JavaScript: Node.js, Express, EJS pages and SQL Server.

It worked, but looking back I can see what I did not know yet. It listed answers one by one and gave a single approval rate, so nobody could tell a real problem from a bad day. So I went back to the same idea in my own time and rebuilt it from zero, with the experience I have gained since then. The code, the design and the data model are all new.

| | Internship version | Pulso |
| --- | --- | --- |
| Results | One answer after another, one approval rate | Margins of error, group comparison, change over time |
| Anonymity | Every answer shown with name and email | Chosen for each campaign, with protection for small groups |
| Questions | Score from 1 to 5, with a comment | Recommendation, score, multiple choice and free text |
| Stack | Node.js, Express, SQL Server | Python, FastAPI, PostgreSQL, pandas, SciPy |
| Automated tests | None | Statistics, privacy, email and access rules |

**Results, before and after**

| Before | After |
| --- | --- |
| ![Old results page](docs/images/before/results.jpg) | ![New results page](docs/images/analysis.jpg) |

**Campaigns, before and after**

| Before | After |
| --- | --- |
| ![Old campaign list](docs/images/before/campaigns.jpg) | ![New campaign list](docs/images/campaigns.jpg) |

**Answering, before and after**

| Before | After |
| --- | --- |
| ![Old survey form](docs/images/before/survey.jpg) | ![New survey form](docs/images/survey.jpg) |

The "before" images are the original pages with invented data. The company's name and logo were removed.

## Run it on your computer

You need Docker and Python 3.12 or newer.

```
python -m venv .venv
.venv/Scripts/activate            # Linux and macOS: source .venv/bin/activate
pip install -e ".[dev]"
python scripts/setup_env.py
docker compose up -d --wait
python -m app.cli demo
```

Open http://localhost:8011 and create an account or try it without one. The company, its people and every answer are fictional.

For the real system run `python -m app.cli start`. It asks for the first administrator and opens on http://localhost:8012. While developing, no email leaves your computer: Mailpit shows them all at http://localhost:8025. To send for real, fill in the `SMTP_` lines in `.env`.

## What it does

- **Campaigns:** four kinds of question, draft, preview, sending, one reminder a day for people who have not answered, closing date, and copies that build a history.
- **People:** groups, search and CSV import. Deleting a person erases their name, email and comments.
- **Results:** net promoter score, averages with 95% intervals, comparison between groups, what moves with the score, change over time and comments by theme.
- **Sharing:** links that expire in 30 days and can be cancelled, plus Excel and CSV files.
- **English and Portuguese,** on desktop and phone.

| Building a campaign | Following it |
| --- | --- |
| ![Campaign editor](docs/images/builder.jpg) | ![Campaign progress](docs/images/follow.jpg) |

## The two hard parts

**Anonymity that survives arithmetic.** Hiding a group of four is not enough: anyone can subtract the visible groups from the total and find it. Small groups are merged, and when they are still too few, they leave the total as well. All results, exports and shared links pass through one function, [`privacy.release`](app/analytics/privacy.py). An anonymous answer is stored without any reference to the invitation it came from.

**Not crying wolf.** With several groups, one always looks worst. Pulso warns about a group only when a permutation test, corrected for the number of groups, says chance is an unlikely explanation *and* the gap is big enough to matter. [docs/STATISTICS.md](docs/STATISTICS.md) explains each method, its limits and why I chose it.

## How it is built

| Part | Choice |
| --- | --- |
| Server | Python, FastAPI, Jinja2 |
| Data | PostgreSQL, SQLAlchemy, Alembic |
| Analysis | pandas, NumPy, SciPy |
| Browser | Plain JavaScript and SVG charts, no framework or build step |

```
app/analytics   pure functions: privacy, statistics, comment themes
app/services    the rules: campaigns, answers, email, results, exports
app/web         routes, templates, styles and scripts
app/core        settings, database, security, translation
```

## Publishing the demo

`render.yaml` describes a free web service on Render. It needs one value, `DATABASE_URL`, from a free Neon database. The demo creates its tables and fictional data when it starts, and renews them when they are more than eight days old. The fictional people never get email. To send to the real addresses a visitor adds, publish `scripts/gmail_sender.gs` in a Gmail account and save its address as `MAIL_WEBHOOK`: free hosting blocks SMTP, so the demo sends over HTTPS, up to 30 emails a day for each visitor.

Each visitor works in a PostgreSQL schema of their own, copied from the fictional data in a single round trip to the database. Its name travels in the cookie and in every link created there, so a survey also opens on another device. An account keeps its copy for seven days and can sign in from any device; a quick try without an account is erased after three hours or when the visitor leaves. Nobody can reach the original data, and there are limits on how many can exist and how large each one can grow.

## Tests

`bash scripts/test.sh` runs every file at the same time, each with its own database. The expected statistics were worked out by hand. Other tests submit the same survey six times at once, try to find a hidden group, and send email through real SMTP to Mailpit.

## Limits

- Themes come from a keyword list, not from a language model. It is easy to check, and it misses irony.
- Emails go out from the web process. That suits hundreds of people; for thousands it would need a job queue.
- Someone with direct access to the database can see who has answered, and could try to match that with the order the answers were written. Anonymity protects people from the readers of the results, not from the server's owner.
