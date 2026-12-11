"""Build the ordered list of trials (pages) for one session."""
import random


def build_trials(cfg, seed=None):
    """Return (trials, seed).

    One trial is one page: a question, the test signals it shows (in display order) and
    which repetition it is. With splitTestSignals every test signal of the question gets
    its own page, so shuffleQuestions mixes individual stimuli across the whole test.
    """
    rand_cfg = cfg["randomization"]
    if seed is None:
        seed = rand_cfg["seed"]
    if seed is None:
        seed = random.SystemRandom().randrange(1, 2**31)
    rng = random.Random(seed)

    trials = []
    for q in cfg["questions"]:
        n_signals = len(q["stimuli"]["testSignals"])
        for rep in range(1, q["repetitions"] + 1):
            groups = [[i] for i in range(n_signals)] if q["splitTestSignals"] else [list(range(n_signals))]
            if q["splitTestSignals"] and q["shuffleTestSignals"]:
                rng.shuffle(groups)
            for group in groups:
                order = list(group)
                if q["shuffleTestSignals"]:
                    rng.shuffle(order)
                trials.append({
                    "questionIndex": q["index"],
                    "questionId": q["id"],
                    "repetition": rep,
                    "testSignalOrder": order,
                })

    if rand_cfg["shuffleQuestions"]:
        rng.shuffle(trials)
    for i, t in enumerate(trials):
        t["trialIndex"] = i
    return trials, seed
