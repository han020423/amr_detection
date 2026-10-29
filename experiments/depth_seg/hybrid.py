"""섞는 방식: voxel 덩어리는 유지하고, 덩어리 안을 grid 연결로 다시 나눠 큰 조각이 둘 이상일 때만 분리.
작은 조각은 버리지 않고 가장 가까운 큰 조각에 다시 붙인다(물체를 잃지 않게).
"""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree


def grid_labels(points, u, v, valid, stride, fx, a, k):
    """valid 점들의 화면 격자 연결 번호(valid 아닌 점은 -1). organized_seg.grid_segments와 같은 연결 규칙."""
    rows, cols = v // stride, u // stride
    h, w = rows.max() + 1, cols.max() + 1
    index = np.full((h, w), -1, np.int64)
    sel = np.nonzero(valid)[0]
    index[rows[sel], cols[sel]] = sel
    xyz = np.full((h, w, 3), np.nan, np.float32)
    xyz[rows[sel], cols[sel]] = points[sel]
    src, dst = [], []
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        if dc >= 0:
            a0, a1 = (slice(0, h - dr), slice(0, w - dc)), (slice(dr, h), slice(dc, w))
        else:
            a0, a1 = (slice(0, h - dr), slice(1, w)), (slice(dr, h), slice(0, w - 1))
        i0, i1, p0, p1 = index[a0], index[a1], xyz[a0], xyz[a1]
        z = np.fmax(p0[..., 2], p1[..., 2])
        ok = (i0 >= 0) & (i1 >= 0) & (np.linalg.norm(p0 - p1, axis=2) <= a * z * stride / fx + k * z * z)
        src.append(i0[ok]); dst.append(i1[ok])
    src, dst = np.concatenate(src), np.concatenate(dst)
    graph = coo_matrix((np.ones(len(src), np.int8), (src, dst)), shape=(len(points), len(points)))
    _, labels = connected_components(graph, directed=False)
    out = np.full(len(points), -1, np.int64)
    out[sel] = labels[sel]
    return out


def split_clusters(points, cluster_of_point, n_clusters, labels, voxel_m, big_voxels):
    """voxel 덩어리별로 grid 조각을 보고 나눈다. 반환: 점 인덱스 무리 목록(가까운 순 정렬은 호출 쪽)."""
    groups = []
    for c in range(n_clusters):
        members = np.nonzero(cluster_of_point == c)[0]
        parts = {}
        for lab in np.unique(labels[members]):
            parts[lab] = members[labels[members] == lab]
        sizes = {lab: len(np.unique(np.floor(points[m] / voxel_m).astype(np.int64), axis=0)) for lab, m in parts.items()}
        big = [lab for lab, s in sizes.items() if s >= big_voxels]
        if len(big) < 2:
            groups.append(members)  # 나눌 근거 없음: 원래 덩어리 그대로
            continue
        trees = {lab: cKDTree(points[parts[lab]]) for lab in big}
        merged = {lab: [parts[lab]] for lab in big}
        for lab, m in parts.items():
            if lab in big:
                continue
            # 작은 조각: 가장 가까운 큰 조각에 붙임(조각 점들과 큰 조각 사이 최소 거리 기준)
            best = min(big, key=lambda b: trees[b].query(points[m], k=1)[0].min())
            merged[best].append(m)
        groups += [np.concatenate(ms) for ms in merged.values()]
    return groups
