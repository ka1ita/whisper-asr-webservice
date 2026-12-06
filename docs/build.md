## Development Environment

Install poetry v2.X with following command:

```shell
pip3 install poetry
```

### Installation

Install dependencies for cpu

```shell
poetry install --extras cpu
```

Install dependencies for cuda

```shell
poetry install --extras cuda
```

Install the Qwen3-ASR package (needed for `ASR_ENGINE=qwen3_asr`) without its declared dependencies -
those pull in `gradio`/`flask` for its demo UI; the ones the engine needs are already in `pyproject.toml`:

```shell
poetry run pip install --no-deps qwen-asr==0.0.6
```

!!! Note
    By default, this will install the CPU version of PyTorch. For GPU support, you'll need to install the appropriate CUDA version of PyTorch separately:
    ```shell
    # For CUDA support (example for CUDA 11.8):
    pip3 install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu121
    ```

### Run

Starting the Webservice:

```shell
poetry run asr-webservice --host 0.0.0.0 --port 9000
```

### Build

=== ":octicons-file-code-16: `Docker`"

    With `Dockerfile`:

    === ":octicons-file-code-16: `CPU`"
    
        ```shell
        # Build Image
        docker build -t asr-webservice .
        
        # Run Container
        docker run -d -p 9000:9000 asr-webservice
        # or with specific model
        docker run -d -p 9000:9000 -e ASR_MODEL=base asr-webservice
        ```
    
    === ":octicons-file-code-16: `GPU`"
    
        ```shell
        # Build Image
        docker build -f Dockerfile.gpu -t asr-webservice-gpu .
        
        # Run Container
        docker run -d --gpus all -p 9000:9000 asr-webservice-gpu
        # or with specific model
        docker run -d --gpus all -p 9000:9000 -e ASR_MODEL=base asr-webservice-gpu
        ```

    With `docker-compose`:
    
    === ":octicons-file-code-16: `CPU`"
    
        ```shell
        docker-compose up --build
        ```
    
    === ":octicons-file-code-16: `GPU`"
    
        ```shell
        docker-compose -f docker-compose.gpu.yml up --build
        ```
=== ":octicons-file-code-16: `Poetry`"

    Build .whl package
    
    ```shell
    poetry build
    ```