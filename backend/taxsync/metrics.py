"""Prometheus metrics (scraped from /metrics)."""
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY = CollectorRegistry()
HTTP_REQUESTS = Counter("taxsync_http_requests_total", "HTTP requests", ["method", "endpoint", "status"], registry=REGISTRY)
HTTP_LATENCY = Histogram("taxsync_http_request_seconds", "HTTP request time", ["endpoint"], registry=REGISTRY,
                         buckets=(.01, .05, .1, .25, .5, 1, 2.5, 5, 10))
JOBS = Counter("taxsync_jobs_total", "Finished background jobs", ["status"], registry=REGISTRY)
JOB_SECONDS = Histogram("taxsync_job_seconds", "Time to process one upload job", registry=REGISTRY,
                        buckets=(1, 2, 5, 10, 20, 40, 80, 160))
DOCUMENTS = Counter("taxsync_documents_total", "Documents read", ["doc_type"], registry=REGISTRY)
QUEUE = Gauge("taxsync_job_queue_size", "Jobs waiting for the model worker", registry=REGISTRY)
MODELS_READY = Gauge("taxsync_models_ready", "1 when the three models are loaded", registry=REGISTRY)
RETENTION_DELETED = Counter("taxsync_retention_deleted_cases_total", "Cases removed by the retention job", registry=REGISTRY)

# ---------------------------------------------------------------- model monitoring (no personal data)
DOC_TYPE_CONF = Histogram("taxsync_doctype_confidence", "Document-type confidence (CNN + keywords)", ["doc_type"],
                          registry=REGISTRY, buckets=(.3, .5, .6, .7, .8, .9, .95, .99, 1))
DOC_SECONDS = Histogram("taxsync_document_seconds", "Time to read one document", ["doc_type"], registry=REGISTRY,
                        buckets=(1, 2, 4, 8, 15, 30, 60, 120))
FIELD_CONF = Histogram("taxsync_field_confidence", "Confidence of fields found by LayoutLMv3", ["doc_type"],
                       registry=REGISTRY, buckets=(.3, .5, .6, .7, .8, .9, .95, .99, 1))
FIELDS_FOUND = Counter("taxsync_fields_total", "Fields found, by which model found them", ["doc_type", "source"],
                       registry=REGISTRY)
PART_B_CHECKS = Counter("taxsync_partb_checks_total", "Form 16 Part B employer totals checked", ["result"],
                        registry=REGISTRY)
CORRECTIONS = Counter("taxsync_corrections_total", "Values the user corrected", ["doc_type", "field", "source"],
                      registry=REGISTRY)
SAMPLES = Counter("taxsync_training_samples_total", "Training samples built from corrections", ["status"],
                  registry=REGISTRY)
