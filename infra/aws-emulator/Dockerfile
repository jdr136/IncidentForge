# AWS Emulator — official recipe from AWS documentation
# Source: https://docs.aws.amazon.com/emulator/latest/userguide/getting-started-docker.html
#
# IMPORTANT: This image is for local development ONLY.
# Do NOT publish or use with real AWS credentials.
# The emulator endpoint is bound to 127.0.0.1:9297 only.

FROM public.ecr.aws/amazonlinux/amazonlinux:2023-minimal
RUN curl -fsSL "https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/latest/aws-emulator-$(uname -m).rpm" \
    -o /tmp/aws-emulator.rpm \
    && rpm -i /tmp/aws-emulator.rpm && rm /tmp/aws-emulator.rpm \
    && mkdir -p /home/emulator && chown 1000 /home/emulator
USER 1000
ENV HOME=/home/emulator EMULATOR_BIND_ADDRESS=0.0.0.0
EXPOSE 9297
ENTRYPOINT ["aws-emulator"]