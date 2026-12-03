import os
bind = '0.0.0.0:' + os.environ.get('PORT', '10000')
workers = 1  # SQLite, one scheduler and background job threads share this process.
worker_class = 'gthread'
threads = 8
timeout = 120
graceful_timeout = 30
accesslog = None
errorlog = '-'
limit_request_line = 4094
limit_request_fields = 60
max_requests = 0  # No automatic recycling while a creative job is running.
