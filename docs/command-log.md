# FridgeKeeper 실행 명령어 기록

최종 Word 보고서에 사용할 실행 명령어 기록이다. 사용자가 실행을 확인한 명령어와, 이번 단계에서 사용자의 명시적 요청으로 AI가 실제 실행한 Git 명령어를 구분하여 실행 순서대로 기록한다.

- 아래 1~7번은 사용자가 실행을 확인한 명령어이다. 실제 출력과 실행 시각은 제공되지 않아 미확인으로 남긴다.
- 명령어는 실행 당시 형태를 유지한다. 코드 블록의 `\t`는 원래 명령어의 리터럴 표기이다.
- 계획 중인 Docker build/run 명령어는 실행 기록에 미리 추가하지 않는다.
- 사용자 실행 명령어는 실행 확인 후 다음 번호로 추가한다. 이번 단계의 Git 명령어는 사용자 요청에 따라 AI가 실제 실행한 결과를 기록한다. 제안만 한 명령어는 포함하지 않는다.
- 비밀번호, 서비스 키, 세션 식별자 등은 명령어와 출력에서 `[마스킹]`으로 대체한다.

## 확인된 실행 기록

### 1. 기존 MySQL 및 Redis 컨테이너 시작

```bash
docker start mysql myredis
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공. 현재 컨테이너 상태는 이 기록만으로 확정하지 않음.

### 2. 컨테이너 상태 및 포트 조회

```bash
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공

### 3. 프론트엔드 실습 코드 복사

```bash
cp -a ~/html/. ~/fridgekeeper/frontend/
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공

### 4. PHP CRUD 실습 코드 복사

```bash
cp -a ~/php/task/. ~/fridgekeeper/food-api/
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공

### 5. FastAPI 인증 실습 코드 복사

```bash
cp -a ~/fastapi/user/. ~/fridgekeeper/auth-api/
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공

### 6. 프로젝트 파일 목록 확인

```bash
find ~/fridgekeeper -maxdepth 2 -type f | sort
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공

### 7. 프로젝트 디스크 사용량 확인

```bash
du -sh ~/fridgekeeper
```

- 실행 확인: 사용자 확인 완료
- 실행 시각: 미확인
- 결과: 실제 출력 미제공

### 8. Git 작업

```bash
git init -b main
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. main 브랜치의 로컬 저장소 초기화; 커밋과 원격 연결은 수행하지 않음.

### 9. Git 작업

```bash
git check-ignore -v --no-index .env auth-api/__pycache__/main.cpython-311.pyc frontend/app_backup_w9.js frontend/index_backup_w10.html frontend/login_backup_w10.html food-api/redis_session_get.php db/backups/example.sql db/mysql_dump.sql app.log
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. .env, Python 캐시, 실습 백업, 진단 페이지, 대표 DB 덤프 및 로그의 제외 규칙 확인.

### 10. Git 작업

```bash
git check-ignore --no-index .env.example AGENTS.md docs/command-log.md db/schema.sql
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 종료 코드 1: 일치하는 제외 규칙 없음. 예시 환경 파일, 개발 규칙, 문서 및 SQL 스키마 추적 가능.

### 11. Git 작업

```bash
git add -- .gitignore .env.example AGENTS.md docs/command-log.md auth-api/Dockerfile auth-api/requirements.txt auth-api/main.py frontend/index.html frontend/login.html frontend/app.js food-api/database.php food-api/redis_session.php food-api/task-add.php food-api/task-delete.php food-api/task-edit.php food-api/task-search.php food-api/task-single.php food-api/tasks-list.php
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 승인된 파일 18개만 스테이징.

### 12. Git 작업

```bash
git status --short
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 승인된 파일 18개가 신규 추가(A) 상태. 문서는 실행 기록 갱신으로 작업 트리 변경이 있을 수 있으며 마지막에 재스테이징함.

### 13. Git 작업

```bash
git diff --cached --name-only
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 스테이징 파일 18개 확인; 제외 대상 없음.

### 14. Git 작업

```bash
git diff --cached --stat
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 최초 스테이징 변경 통계 확인. 이후 명령어 기록 추가분은 마지막에 문서에 반영함.

### 15. Git 작업

```bash
git diff --cached --check
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 종료 코드 2. 기존 PHP CRUD 6개 파일의 CRLF 줄바꿈 및 HTML 줄 끝 공백을 지적함. 서비스 소스를 수정하지 않고 결과를 기록한 뒤 최종 문서 스테이징을 진행함.

### 16. Git 최종 확인

```bash
git add docs/command-log.md
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 이번 단계에서 실행한 Git 명령어와 최종 검사 기록을 포함한 문서를 재스테이징.

### 17. Git 최종 확인

```bash
git status --short
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 최종 대상 18개가 모두 A 상태이며 작업 트리의 추가 변경 없음.

### 18. Git 최종 확인

```bash
git diff --cached --name-only
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 승인된 18개 파일만 포함. .env, 캐시, 실습 백업, 진단 페이지, DB 덤프 제외.

### 19. Git 최종 확인

```bash
git diff --cached --stat
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 최종 스테이징 변경 통계 확인.

### 20. Git 최종 확인

```bash
git diff --cached --check
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 종료 코드 2. 기존 PHP CRUD 파일의 CRLF 및 HTML 줄 끝 공백 지적이 유지됨. 소스 형식은 이번 단계에서 수정하지 않음.

### 21. Git 최종 확인

```bash
git diff --cached --no-ext-diff --no-color
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 스테이징된 실제 추가 내용을 메모리에서 민감정보 패턴으로 재검사했으며 후보 없음. 소스와 설정값은 검사 출력에 노출하지 않음.

### 22. Git 최종 확인

```bash
git diff --name-only
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 최종 작업 트리와 스테이징 내용 사이의 차이 없음.

### 23. 줄바꿈 및 공백 점검

```bash
git diff --cached --check
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 종료 코드 2. food-api/task-add.php: 40건, food-api/task-delete.php: 31건, food-api/task-edit.php: 40건, food-api/task-search.php: 50건, food-api/task-single.php: 48건, food-api/tasks-list.php: 51건, frontend/index.html: 1건, frontend/login.html: 2건.

### 24. 줄바꿈 및 공백 점검

```bash
git status --short
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 기존 18개 파일 스테이징 상태 확인. 실행 기록 문서는 이번 명령어 기록으로 작업 트리 변경이 발생하며 마지막에 재스테이징함.

이번 단계 검증: PHP 6개 파일의 CRLF 총 260개를 LF로 정규화하고, 그중 시작 태그 앞 빈 줄이 있는 4개 파일에서 빈 줄을 제거했다. HTML의 script/style 외부 빈 줄 공백 3건을 제거했다. PHP 본문은 줄바꿈 정규화 외에 동일하며, HTML의 script 내용과 JavaScript·Python 파일은 변경하지 않았다. Python 문법 검사는 캐시 생성 없이 통과했다. 로컬 PHP CLI가 없어 PHP 문법 검사는 실행하지 못했다. 무시된 실습 백업·진단 페이지는 변경하지 않았다.

### 25. LF 정규화 및 검사

```bash
git add -- .gitattributes
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. LF 줄바꿈 속성 파일 추가.

### 26. LF 정규화 및 검사

```bash
git add --renormalize -- food-api/task-add.php food-api/task-delete.php food-api/task-edit.php food-api/task-search.php food-api/task-single.php food-api/tasks-list.php frontend/index.html frontend/login.html docs/command-log.md
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 수정한 PHP·HTML과 실행 기록을 재정규화하여 스테이징.

### 27. LF 정규화 및 검사

```bash
git check-attr text eol -- food-api/task-add.php auth-api/main.py frontend/app.js frontend/index.html docs/command-log.md db/schema.sql
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. PHP, Python, JavaScript, HTML, Markdown, SQL에 text 및 eol=lf 적용 확인.

### 28. LF 정규화 및 검사

```bash
git diff --cached --check
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 종료 코드 0, 공백 및 줄바꿈 오류 없음.

### 29. LF 정규화 최종 확인

```bash
git add docs/command-log.md
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 이번 단계에서 실행한 모든 Git 명령어와 최종 검사 기록을 재스테이징.

### 30. LF 정규화 최종 확인

```bash
git diff --cached --check
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 최종 문서 포함 종료 코드 0, 공백 및 줄바꿈 오류 없음.

### 31. LF 정규화 최종 확인

```bash
git status --short
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 총 19개 파일이 A 상태이며 작업 트리에 남은 변경 없음.

### 32. LF 정규화 최종 확인

```bash
git diff --cached --name-only
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 기존 승인 파일 18개와 .gitattributes만 스테이징.

### 33. LF 정규화 최종 확인

```bash
git diff --cached --stat
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 최종 스테이징 통계 확인.

### 34. LF 정규화 최종 확인

```bash
git diff --name-only
```

- 실행 주체: 사용자 명시적 요청에 따른 AI 실행
- 실행 위치: `/home/hyungjin/fridgekeeper`
- 결과: 성공. 작업 트리와 스테이징 차이 없음.

## 향후 기록 양식 — 미실행 템플릿

아래 양식은 실행 기록이 아니다. 사용자가 실제 실행을 확인하면 복사하여 위 실행 기록의 다음 번호부터 추가한다. Docker 이미지 빌드·실행·배포와 영속성 검증에도 같은 양식을 사용한다.

```text
### <다음 번호>. <작업 목적>

명령어: <실제 실행한 명령어를 bash 코드 블록으로 기록>
실행 확인: <사용자가 실행을 확인한 내용>
실행 시각: <확인된 시각 및 시간대 / 미확인>
대상: <해당하는 서버·네트워크·컨테이너·이미지 태그·포트>
사전 승인: <필요한 작업이면 사용자 승인 내용 / 해당 없음>
결과: <민감정보를 마스킹한 실제 출력 또는 확인된 결과>
검증: <실제 확인한 검증 내용 / 미확인>
관련 변경 파일: <경로 / 해당 없음>
```
