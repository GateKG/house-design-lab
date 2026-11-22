# Usability sessions

The proposal's fourth success criterion: **in five sessions, at least four people find their villa's
biggest heat source and its best free change within five minutes.** Results go in
`results/usability_sessions.csv` (one row per person).

## Who

Five people who might plan or own a villa, without building-energy training (family, friends,
classmates). Note whether each one owns a villa, but never their name.

## Setup (about 15 minutes per person)

1. Open the website on a laptop or phone, on the default villa ("Start again").
2. Read the script below; do not help with the site after that. Answer only "what does this word mean?".
3. Start a timer when they start task 1. Stop it for each task when they say the answer out loud.

## Script

> "This website estimates how much heat gets into a villa in the UAE and what would cut it. Please
> describe a villa you know: your own, your family's, or one you would like to build. You can use the form
> or type a description in your own words. Then tell me two things: which part of the villa lets in the
> most heat, and the best change that costs nothing at the design stage. Think aloud as you go. There are
> no wrong answers; I am testing the website, not you."

## What to write down

| Column | What |
|---|---|
| `person` | P1 to P5 |
| `device` | laptop or phone |
| `owns_villa` | yes or no |
| `used` | form, assistant, or both |
| `source_seconds` | time until they name the biggest heat source |
| `source_right` | yes if it matches the "Where the heat comes in" card for their villa |
| `free_change_seconds` | time until they name the best free change |
| `free_change_right` | yes if it matches the top of "Free at the design stage" |
| `comment` | the most useful thing they said, in a few words |

A session counts as a success when both answers are right and each took under five minutes. The
criterion is met with four or more successes out of five.

## Grading the assistant's explanations

The proposal also promises a sample of the assistant's answers graded by hand. During or after the
sessions, copy ten of the assistant's replies into `results/assistant_graded.csv` with two marks from 1
(poor) to 5 (excellent): **correct** (does it match the numbers on the page?) and **clear** (would the
person understand it?).
