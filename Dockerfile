FROM registry.access.redhat.com/ubi9/python-39

WORKDIR /opt/app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY operator.py ./

ENV PYTHONUNBUFFERED=1

CMD ["kopf", "run", "--standalone", "/opt/app/operator.py"]
