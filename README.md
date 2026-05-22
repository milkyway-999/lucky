# PDF/PPT 주제 분류기

PDF, PPTX 파일을 동일 주제별로 자동 분리하는 도구. PDF 책갈피(bookmark) 기능을 사용할 수 없는 경우가 다수인 환경을 가정하고, **문서 본문 텍스트**와 **메타데이터**를 기반으로 주제를 판별한다.

---

## 주제 분리 기준 초안 (Topic Separation Criteria — Draft)

문서 자체 구조에 의존하지 않고, 다음 신호들을 **가중 합산**하여 주제 벡터를 생성한 뒤 클러스터링한다.

### 1. 텍스트 신호 (Primary)

| # | 신호 | 추출 방법 | 가중치(초안) | 비고 |
|---|------|-----------|--------------|------|
| T1 | **제목/표지 텍스트** | PDF 1페이지, PPT 첫 슬라이드 / 슬라이드 마스터 | 3.0 | 주제를 가장 직접적으로 드러냄 |
| T2 | **헤딩(큰 글자)** | 폰트 크기 상위 N% 텍스트 | 2.0 | 폰트 크기 분포의 상위 분위수 사용 |
| T3 | **목차/Agenda** | "목차", "Contents", "Agenda", "Index" 직후 텍스트 | 2.5 | 정규식 + 휴리스틱 |
| T4 | **본문 키워드** | TF-IDF 상위 키워드 | 1.0 | 문서 전체 |
| T5 | **반복 출현어** | 페이지/슬라이드 절반 이상에 등장 | 1.5 | 헤더·푸터·로고 텍스트 가능성 |

### 2. 메타데이터 신호 (Secondary)

| # | 신호 | 가중치(초안) |
|---|------|--------------|
| M1 | 파일명 토큰 | 1.5 |
| M2 | PDF/PPT Title 메타 | 1.0 |
| M3 | Author / Company | 0.5 |
| M4 | 생성 시점(분기 단위) | 0.3 |

### 3. 분류 파이프라인

```
[파일] → 텍스트/메타 추출 → 정규화(소문자·불용어·기호 제거) → 
       → 임베딩 (다국어 sentence embedding, 미사용 시 TF-IDF fallback) →
       → 클러스터링 (HDBSCAN 우선, 실패 시 KMeans + Silhouette 자동튜닝) →
       → 클러스터 대표 키워드 추출(c-TF-IDF) → 폴더명 부여 → 파일 이동/복사
```

### 4. 엣지케이스 처리

- **스캔 PDF (텍스트 없음)**: OCR 미적용 시 파일명·메타데이터만으로 별도 `_no_text_` 클러스터로 분리. (OCR 옵션 `--ocr` 향후 확장)
- **다국어 혼재**: 다국어 임베딩 모델(`paraphrase-multilingual-MiniLM-L12-v2`) 사용 권장.
- **너무 짧은 문서(< 50 token)**: 메타데이터 가중치 자동 상향.
- **잡음 텍스트(헤더/푸터 반복)**: T5에서 검출한 반복 문자열을 본문에서 차감.

### 5. 사용자 검증 가능성

- 각 클러스터에 대해 **대표 키워드 Top-K**와 **클러스터 내부 응집도(silhouette)** 를 리포트로 출력 → 사용자가 임계값을 조절하며 재실행 가능.

---

## 설치

```bash
pip install -r requirements.txt
```

`sentence-transformers`가 미설치되어도 TF-IDF 기반 fallback 으로 동작한다.

## 사용법

```bash
# 기본: ./input 폴더의 PDF/PPT를 ./output 아래 주제별 폴더로 복사
python -m lucky.main --input ./input --output ./output

# 클러스터 수 직접 지정
python -m lucky.main --input ./input --output ./output --k 5

# 파일을 이동(move) 모드
python -m lucky.main --input ./input --output ./output --mode move

# 리포트만 보고 실제 이동/복사는 하지 않음 (dry-run)
python -m lucky.main --input ./input --output ./output --dry-run
```

실행 후 `output/_report.json` 에 각 클러스터의 대표 키워드, 소속 파일, 응집도가 기록된다.

## 한계 및 후속 작업

- 스캔 PDF에 대한 OCR 미지원 (Tesseract 연동 예정)
- 표·도표 내 텍스트 추출 정확도 한계
- 클러스터 폴더명은 c-TF-IDF 상위 키워드 조합 → 사람이 보기 좋게 후처리 필요
