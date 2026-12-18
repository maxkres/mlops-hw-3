FROM python:3.12.9-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "import urllib.request as u; root='https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/'; u.urlretrieve(root+'tokenizer.json','/tokenizer.json'); u.urlretrieve(root+'onnx/model_quantized.onnx','/e5.onnx')"
COPY . .
