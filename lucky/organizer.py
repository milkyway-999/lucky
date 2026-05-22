"""분류 결과에 따라 파일을 주제별 폴더로 정리하고 리포트를 작성한다."""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .classifier import ClusterResult
from .extractor import ExtractedDoc


SAFE_NAME_RE = re.compile(r"[^\w가-힣\-]+", re.UNICODE)


def _folder_name(cluster_id: int, keywords: Sequence[str]) -> str:
    if cluster_id == -1:
        return "_unclassified"
    if not keywords:
        return f"topic_{cluster_id:02d}"
    parts = []
    for kw in keywords[:3]:
        safe = SAFE_NAME_RE.sub("_", kw).strip("_")
        if safe:
            parts.append(safe)
    label = "-".join(parts) if parts else f"topic_{cluster_id:02d}"
    return f"{cluster_id:02d}_{label}"[:80]


@dataclass
class OrganizeReport:
    output_dir: Path
    method: str
    embedding_backend: str
    silhouette: float
    clusters: list[dict]

    def to_dict(self) -> dict:
        return {
            "output_dir": str(self.output_dir),
            "clustering_method": self.method,
            "embedding_backend": self.embedding_backend,
            "silhouette_score": round(self.silhouette, 4),
            "clusters": self.clusters,
        }


def organize(
    docs: Sequence[ExtractedDoc],
    result: ClusterResult,
    output_dir: Path,
    mode: str = "copy",
    dry_run: bool = False,
) -> OrganizeReport:
    output_dir = Path(output_dir)
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)

    grouped: dict[int, list[ExtractedDoc]] = {}
    for label, doc in zip(result.labels, docs):
        grouped.setdefault(label, []).append(doc)

    clusters_report: list[dict] = []
    for cid in sorted(grouped):
        kws = result.keywords.get(cid, [])
        folder = output_dir / _folder_name(cid, kws)
        if not dry_run:
            folder.mkdir(parents=True, exist_ok=True)

        files_info = []
        for doc in grouped[cid]:
            target = folder / doc.path.name
            if not dry_run:
                if mode == "move":
                    shutil.move(str(doc.path), str(target))
                else:
                    shutil.copy2(str(doc.path), str(target))
            files_info.append(
                {
                    "source": str(doc.path),
                    "target": str(target),
                    "title": doc.title,
                    "pages": doc.page_count,
                }
            )

        clusters_report.append(
            {
                "cluster_id": cid,
                "folder": str(folder),
                "keywords": kws,
                "file_count": len(files_info),
                "files": files_info,
            }
        )

    report = OrganizeReport(
        output_dir=output_dir,
        method=result.method,
        embedding_backend=result.embedding_backend,
        silhouette=result.silhouette,
        clusters=clusters_report,
    )

    if not dry_run:
        with (output_dir / "_report.json").open("w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)

    return report
