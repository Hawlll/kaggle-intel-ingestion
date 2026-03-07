import json
import boto3
import os

s3 = boto3.client('s3')
bedrock = boto3.client('bedrock-runtime')
dynamodb = boto3.resource('dynamodb')

def handler(event, context):
    # 1. Get info from S3 Trigger
    bucket = event['Records'][0]['s3']['bucket']['name']
    key = event['Records'][0]['s3']['object']['key']
    
    # 2. Download and read code
    response = s3.get_object(Bucket=bucket, Key=key)
    code_body = response['Body'].read().decode('utf-8')

    # 3. Request Intelligence from Bedrock (Claude 3 Sonnet)
    # In analyzer.py
    prompt = f"""
    You are a Kaggle Code Analyzer. Analyze this notebook and extract technical strategies.
    
    CRITICAL INSTRUCTIONS:
    - OUTPUT ONLY VALID JSON. 
    - DO NOT include introductory text, markdown formatting (like ```json), or follow-up commentary.
    - If a value is unknown, use null.

    REQUIRED SCHEMA:
    {{
        "competition_id": "string",
        "primary_score": float,
        "metric_name": "string",
        "model_type": {{
            "primary": "string", "ensemble_components": ["string"]
            "feature_engineering_tricks": {{
                "selected": ["string"],
                "dropped": ["string"]
            }},
            "magic_formula": "string"
        }}

    Code to analyze:
    {code_body[:40000]}
    """


    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": prompt}]
    })

    # Invoke Model
    response = bedrock.invoke_model(
        modelId="us.anthropic.claude-sonnet-4-6",
        body=body
    )
    
    result = json.loads(response['body'].read())
    insights = result['content'][0]['text']

    # 4. Save to DynamoDB for Dashboard indexing
    table = dynamodb.Table(os.environ['DYNAMO_TABLE'])
    table.put_item(Item={
        'competition_id': key.split('/')[0],
        'notebook_id': key.split('/')[-1],
        'analysis': insights
    })

    return {"status": "analyzed"}
