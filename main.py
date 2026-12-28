"""Exact minimum set cover, least CPU.

For every instance the answer is the fewest subsets whose union is the
whole universe, or -1 when some element sits in no subset.  The method
is a decision search in the style the task rewards: a greedy cover caps
the answer from above, packing and fractional-packing bounds lift it
from below, and when the two disagree an iterative-deepening depth-first
search over uncovered-element bitmasks proves whether a cover of the
lower-bound size exists, then one more, and so on.  Branching always
picks an uncovered element that few subsets contain, tries those subsets
widest-first, drops candidates whose new coverage another candidate
already contains, and memoises uncovered masks that failed at a given
remaining depth so no dead state is proved twice.
"""

import os


def solve(U, masks):
    full = (1 << U) - 1
    union = 0
    seen = set()
    uniq = []
    for m in masks:
        union |= m
        if m and m not in seen:
            seen.add(m)
            uniq.append(m)
    if union != full:
        return -1
    if full in seen:
        return 1
    masks = uniq

    # Greedy cover: an upper bound, often already the optimum.
    uncovered = full
    upper = 0
    while uncovered:
        best = 0
        best_gain = -1
        for m in masks:
            gain = (m & uncovered).bit_count()
            if gain > best_gain:
                best_gain = gain
                best = m
        uncovered &= ~best
        upper += 1

    max_size = max(m.bit_count() for m in masks)
    lower = -(-U // max_size)
    if lower >= upper:
        return upper

    # Element -> subsets containing it, and element conflict masks
    # (every element sharing a subset with it) for the packing bound.
    elem_subsets = [[] for _ in range(U)]
    conflict = [0] * U
    for m in masks:
        rest = m
        while rest:
            bit = rest & -rest
            e = bit.bit_length() - 1
            elem_subsets[e].append(m)
            conflict[e] |= m
            rest ^= bit

    # Packing bound: elements no two of which share a subset each need
    # a subset of their own.
    remaining = full
    packing = 0
    while remaining:
        pick = 0
        pick_cost = U + 1
        rest = remaining
        while rest:
            bit = rest & -rest
            e = bit.bit_length() - 1
            cost = (conflict[e] & remaining).bit_count()
            if cost < pick_cost:
                pick_cost = cost
                pick = e
            rest ^= bit
        packing += 1
        remaining &= ~conflict[pick]
    if packing > lower:
        lower = packing
        if lower >= upper:
            return upper

    # Fractional packing bound: hand each element a weight so no subset
    # carries more than one in total; the weights sum to a lower bound.
    order = sorted(range(U), key=lambda e: len(elem_subsets[e]))
    capacity = [1.0] * len(masks)
    index_of = {m: i for i, m in enumerate(masks)}
    elem_index = [[index_of[m] for m in elem_subsets[e]] for e in range(U)]
    weight = 0.0
    for e in order:
        idxs = elem_index[e]
        w = min(capacity[i] for i in idxs)
        if w > 1e-12:
            weight += w
            for i in idxs:
                capacity[i] -= w
    frac = int(weight - 1e-9) + (1 if weight - int(weight) > 1e-9 else 0)
    if frac > lower:
        lower = frac
        if lower >= upper:
            return upper

    # Drop dominated subsets: one contained in another is never needed.
    kept = []
    for m in sorted(masks, key=int.bit_count, reverse=True):
        if not any(m | k == k for k in kept):
            kept.append(m)
    masks = kept
    max_size = max(m.bit_count() for m in masks)

    # Renumber elements rarest-first: the lowest set bit of an uncovered
    # mask is then the hardest element to cover, so branching and the
    # packing bound both start there with no scan.  Subsets stay sorted
    # widest-first, which orders every branch's candidates for free.
    degree = [0] * U
    for m in masks:
        rest = m
        while rest:
            bit = rest & -rest
            degree[bit.bit_length() - 1] += 1
            rest ^= bit
    new_pos = [0] * U
    for i, e in enumerate(sorted(range(U), key=lambda e: degree[e])):
        new_pos[e] = i
    renumbered = []
    for m in masks:
        nm = 0
        rest = m
        while rest:
            bit = rest & -rest
            nm |= 1 << new_pos[bit.bit_length() - 1]
            rest ^= bit
        renumbered.append(nm)
    masks = sorted(renumbered, key=int.bit_count, reverse=True)

    # conflict[e]: every element sharing a subset with e (packing bound).
    # elem_mask[e]: bitmask of the subsets that contain e (branching).
    conflict = [0] * U
    elem_mask = [0] * U
    for i, m in enumerate(masks):
        rest = m
        while rest:
            bit = rest & -rest
            e = bit.bit_length() - 1
            conflict[e] |= m
            elem_mask[e] |= 1 << i
            rest ^= bit

    failed = {}

    def dfs(uncovered, avail, room):
        # State: elements still uncovered, subsets still available
        # (a bitmask over subset indices), subsets still allowed.
        # Branching on the rarest uncovered element tries each subset
        # containing it while excluding the ones already tried, so the
        # same cover is never reached in two orders; an element with a
        # single available subset is forced without branching.
        while True:
            if not uncovered:
                return True
            if room == 0:
                return False
            # Dynamic packing bound on what is left, rarest first:
            # packed elements pairwise share no subset, so each one
            # needs a subset of its own.
            rest = uncovered
            packed = 0
            while rest:
                packed += 1
                if packed > room:
                    return False
                rest &= ~conflict[(rest & -rest).bit_length() - 1]
            if uncovered.bit_count() > room * max_size:
                return False
            key = (uncovered << 64) | avail
            if failed.get(key, -1) >= room:
                return False
            e = (uncovered & -uncovered).bit_length() - 1
            candidates = avail & elem_mask[e]
            if not candidates:
                failed[key] = room
                return False
            if candidates & (candidates - 1) == 0:
                i = candidates.bit_length() - 1
                uncovered &= ~masks[i]
                avail &= ~(1 << i)
                room -= 1
                continue
            break
        excluded = 0
        while candidates:
            bit = candidates & -candidates
            i = bit.bit_length() - 1
            candidates ^= bit
            if dfs(uncovered & ~masks[i], avail & ~(excluded | bit), room - 1):
                return True
            excluded |= bit
        if failed.get(key, -1) < room:
            failed[key] = room
        return False

    all_avail = (1 << len(masks)) - 1
    for k in range(lower, upper):
        if dfs(full, all_avail, k):
            return k
    return upper


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    name = next(n for n in os.listdir(in_dir) if n.endswith(".in"))
    with open(os.path.join(in_dir, name), "rb") as fh:
        ints = list(map(int, fh.read().split()))
    answers = []
    pos = 1
    for _ in range(ints[0]):
        U, M = ints[pos], ints[pos + 1]
        pos += 2
        masks = []
        for _ in range(M):
            k = ints[pos]
            pos += 1
            mask = 0
            for _ in range(k):
                mask |= 1 << ints[pos]
                pos += 1
            masks.append(mask)
        answers.append(str(solve(U, masks)))
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, name[:-3] + ".out")
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
