# Point AWS and GCP SDKs/CLIs at the local emulators.  Usage: source emulators/env.sh
# Fake credentials only: the emulators accept anything. Never put real keys here.

# AWS (moto). The SDKs and AWS CLI v2 honour AWS_ENDPOINT_URL for every service.
export AWS_ENDPOINT_URL=http://localhost:5000
export AWS_ACCESS_KEY_ID=testing
export AWS_SECRET_ACCESS_KEY=testing
export AWS_DEFAULT_REGION=eu-west-1

# GCP. The client libraries read these and skip real authentication.
export STORAGE_EMULATOR_HOST=http://localhost:4443
export PUBSUB_EMULATOR_HOST=localhost:8085
export FIRESTORE_EMULATOR_HOST=localhost:8086
export GOOGLE_CLOUD_PROJECT=tutorial-local

echo "AWS -> $AWS_ENDPOINT_URL, GCS -> $STORAGE_EMULATOR_HOST, Pub/Sub -> $PUBSUB_EMULATOR_HOST, Firestore -> $FIRESTORE_EMULATOR_HOST"
echo "Unset with: unset AWS_ENDPOINT_URL STORAGE_EMULATOR_HOST PUBSUB_EMULATOR_HOST FIRESTORE_EMULATOR_HOST"
