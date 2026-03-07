provider "aws" {
  region = "us-east-1"
}

# --- STORAGE LAYER ---
resource "aws_s3_bucket" "raw_notebooks" {
  bucket = "kaggle-intel-raw-notebooks"
}

resource "aws_s3_bucket" "processed_insights" {
  bucket = "kaggle-intel-processed-insights"
}

resource "aws_dynamodb_table" "kaggle_insights" {
  name         = "KaggleInsights"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "competition_id"
  range_key    = "notebook_id"

  attribute {
    name = "competition_id"
    type = "S"
  }

  attribute {
    name = "notebook_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "global_insights" {
  name         = "CompetitionGlobalInsights"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "competition_id"

  attribute {
    name = "competition_id"
    type = "S"
  }
}

# --- IAM LAYER ---
resource "aws_iam_role" "lambda_exec_role" {
  name = "kaggle_lambda_exec_role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17", Statement = [{
      Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

# Combined Policy updated with Scan permissions for the Summarizer
resource "aws_iam_role_policy" "lambda_master_policy" {
  role = aws_iam_role.lambda_exec_role.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Action = ["bedrock:InvokeModel"],
        Effect = "Allow",
        Resource = [
          "arn:aws:bedrock:*::foundation-model/anthropic.claude-sonnet-4-6",
          "arn:aws:bedrock:*:*:inference-profile/us.anthropic.claude-sonnet-4-6"
        ]
      },
      {
        Action = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"],
        Effect = "Allow",
        Resource = [
          "${aws_s3_bucket.raw_notebooks.arn}",
          "${aws_s3_bucket.raw_notebooks.arn}/*",
          "${aws_s3_bucket.processed_insights.arn}/*"
        ]
      },
      {
        # Added SCAN and more table resources
        Action = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:Scan", "dynamodb:Query"],
        Effect = "Allow",
        Resource = [
          aws_dynamodb_table.kaggle_insights.arn,
          aws_dynamodb_table.global_insights.arn
        ]
      },
      {
        Action   = ["secretsmanager:GetSecretValue"],
        Effect   = "Allow",
        Resource = "arn:aws:secretsmanager:us-east-1:*:secret:KaggleAPICredentials-*"
      },
      {
        Action = [
          "aws-marketplace:ViewSubscriptions",
          "aws-marketplace:Subscribe",
          "aws-marketplace:Unsubscribe"
        ],
        Effect   = "Allow",
        Resource = "*" 
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_logs" {
  role       = aws_iam_role.lambda_exec_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# Role for the Scheduler to trigger Lambda
resource "aws_iam_role" "scheduler_role" {
  name = "kaggle_scheduler_role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17", Statement = [{
      Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "scheduler.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler_invoke_policy" {
  role = aws_iam_role.scheduler_role.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [{
      Action = "lambda:InvokeFunction", Effect = "Allow", Resource = "*"
    }]
  })
}

# --- FUNCTIONS ---
resource "aws_lambda_layer_version" "kaggle_api" {
  filename            = "../kaggle_api_layer.zip"
  layer_name          = "kaggle_api_layer"
  compatible_runtimes = ["python3.11"]
  source_code_hash    = filebase64sha256("../kaggle_api_layer.zip")
}

resource "aws_lambda_function" "ingestor" {
  function_name    = "kaggle_ingestor"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "ingestor.handler"
  runtime          = "python3.11"
  filename         = "../ingestor.zip"
  layers           = [aws_lambda_layer_version.kaggle_api.arn]
  source_code_hash = filebase64sha256("../ingestor.zip")
  timeout          = 120
  memory_size      = 512
  environment {
    variables = {
      RAW_BUCKET        = aws_s3_bucket.raw_notebooks.id
      HOME              = "/tmp"
      KAGGLE_CONFIG_DIR = "/tmp/.kaggle"
    }
  }
}

resource "aws_lambda_function" "analyzer" {
  function_name    = "kaggle_analyzer"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "analyzer.handler"
  runtime          = "python3.11"
  filename         = "../analyzer.zip"
  source_code_hash = filebase64sha256("../analyzer.zip")
  timeout          = 120
  memory_size      = 512
  environment {
    variables = {
        INSIGHTS_BUCKET = aws_s3_bucket.processed_insights.id
        DYNAMO_TABLE    = aws_dynamodb_table.kaggle_insights.name
    }
  }
}

#SUMMARIZER FUNCTION
resource "aws_lambda_function" "summarizer" {
  function_name    = "kaggle_summarizer"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "summarizer.handler"
  runtime          = "python3.11"
  filename         = "../summarizer.zip"
  source_code_hash = filebase64sha256("../summarizer.zip")
  timeout          = 300 # Aggregation takes longer
  memory_size      = 512
  environment {
    variables = {
        SOURCE_TABLE = aws_dynamodb_table.kaggle_insights.name
        GLOBAL_TABLE = aws_dynamodb_table.global_insights.name
    }
  }
}

# --- SCHEDULER ---
resource "aws_scheduler_schedule" "daily_summarizer" {
  name = "daily-kaggle-summarizer"
  flexible_time_window { mode = "OFF" }
  schedule_expression = "cron(0 0 * * ? *)"
  target {
    arn      = aws_lambda_function.summarizer.arn
    role_arn = aws_iam_role.scheduler_role.arn
  }
}

# --- TRIGGERS ---
resource "aws_lambda_permission" "allow_s3_to_call_analyzer" {
  statement_id  = "AllowS3Invoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.analyzer.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = aws_s3_bucket.raw_notebooks.arn
}

resource "aws_s3_bucket_notification" "trigger" {
  bucket = aws_s3_bucket.raw_notebooks.id
  lambda_function {
    lambda_function_arn = aws_lambda_function.analyzer.arn
    events              = ["s3:ObjectCreated:*"]
  }
  depends_on = [aws_lambda_permission.allow_s3_to_call_analyzer]
}
