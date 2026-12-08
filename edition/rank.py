"""Ranking. v1 = newest first. Experiment 2 = weight by my stored feedback."""


def rank(clusters, memory, mode, trace, desk):
    if mode == "memory":
        weights = memory.topic_weights()
        def score(c):
            return sum(weights.get(t, 0) for t in c["topics"])
        ranked = sorted(clusters, key=lambda c: (score(c), c["published"]), reverse=True)
        trace.step("rank", desk=desk, mode=mode, memory_read={"topic_weights": weights},
                   order=[{"id": c["id"], "title": c["title"], "topics": c["topics"], "score": score(c)}
                          for c in ranked])
    else:
        ranked = sorted(clusters, key=lambda c: c["published"], reverse=True)
        trace.step("rank", desk=desk, mode=mode,
                   order=[{"id": c["id"], "title": c["title"], "topics": c["topics"]} for c in ranked])
    return ranked
