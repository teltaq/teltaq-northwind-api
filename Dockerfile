FROM python:3.15-slim
WORKDIR /app
COPY server.py ./
RUN useradd --create-home app
USER app
ENV PORT=8790
EXPOSE 8790
CMD ["python", "server.py", "--host", "0.0.0.0"]
