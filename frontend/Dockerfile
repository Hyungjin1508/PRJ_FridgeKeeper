# 빌드 컨텍스트: frontend. 빌드 단계나 CDN 없이 정적 파일만 제공한다.
FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
# 허용한 파일만 명시적으로 복사해 실습 백업·테스트·문서의 공개를 방지한다.
COPY index.html login.html register.html styles.css api.js auth.js app.js /usr/share/nginx/html/
COPY assets/icons.svg assets/favicon.svg assets/fridge-illustration.svg /usr/share/nginx/html/assets/

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
