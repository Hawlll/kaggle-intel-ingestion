import os
import json
import boto3

# Set these at the top level to ensure the Kaggle library 
# sees them the moment it is imported.
os.environ['HOME'] = '/tmp'
os.environ['KAGGLE_CONFIG_DIR'] = '/tmp/.kaggle'

def get_kaggle_creds():
    secret_name = "KaggleAPICredentials"
    # Ensure this matches your AWS region (e.g., us-east-1)
    client = boto3.client('secretsmanager')
    response = client.get_secret_value(SecretId=secret_name)
    return json.loads(response['SecretString'])

def handler(event, context):
    
    # 1. Create the directory Kaggle expects
    config_path = os.environ['KAGGLE_CONFIG_DIR']
    os.makedirs(config_path, exist_ok=True)
    
    # 2. Prepare credentials
    creds = get_kaggle_creds()
    token_file = os.path.join(config_path, 'kaggle.json')
    
    # 3. Write the token file with strict permissions
    with open(token_file, 'w') as f:
        json.dump({
            "username": creds["KAGGLE_USERNAME"], 
            "key": creds['KAGGLE_KEY']
        }, f)
    os.chmod(token_file, 0o600)
    
    # 4. Import Kaggle inside the handler (Lazy Import)
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()

    comp_id = event.get('competition_id', 'playground-series-s5e11')
    kernels = api.kernels_list(competition=comp_id, page_size=5, sort_by='voteCount')

    s3 = boto3.client('s3')
    raw_bucket = os.environ['RAW_BUCKET']

    for kernel in kernels:
        # Pull the kernel to the writable /tmp directory
        api.kernels_pull(kernel.ref, path='/tmp')
        local_slug = kernel.ref.split('/')[-1]

        # Iterate through downloaded files and upload to S3
        for f in os.listdir('/tmp'):
            # Checking if the file belongs to the current kernel
            if local_slug in f and (f.endswith('.py') or f.endswith('.ipynb')):
                s3_key = f"{comp_id}/{f}"
                s3.upload_file(f"/tmp/{f}", raw_bucket, s3_key)
                print(f"Uploaded {f} to s3://{raw_bucket}/{s3_key}")
                os.remove(f"/tmp/{f}")

    return {"status": "success", "ingested": len(kernels)}
