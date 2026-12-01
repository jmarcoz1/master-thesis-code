# Corrector de C de ACTaaS: gcc + bc + bash y las pruebas de grycap/ACTaaS practices/P1/Face/unittests fijadas por
# commit. Las pruebas originales llaman a /var/tmp/education/ACTaaS/practices/P1/Face/unittests/test_exerciseN.sh y
# ejecutan ./exerciseN_bin en el directorio actual: se instalan en esa ruta y no se modifican.
# Base mínima (no la imagen oficial gcc, de ~1,4 GB) por el margen de disco de los workers (guarda del 80 %).
FROM debian@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
ARG ACTAAS_COMMIT=89ae643f4ae2bbf0814f188247c1b9dc405876bc
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev bc bash curl ca-certificates coreutils \
 && rm -rf /var/lib/apt/lists/*
COPY unittests/ /var/tmp/education/ACTaaS/practices/P1/Face/unittests/
COPY run-tests /usr/local/bin/run-tests
RUN chmod 0755 /usr/local/bin/run-tests /var/tmp/education/ACTaaS/practices/P1/Face/unittests/*.sh \
 && echo "grycap/ACTaaS@${ACTAAS_COMMIT} practices/P1/Face/unittests" > /var/tmp/education/ACTaaS/COMMIT
LABEL org.opencontainers.image.title="actaas-exam-grader-c" actaas.upstream.commit=${ACTAAS_COMMIT}
USER 1000:1000
ENTRYPOINT ["/usr/local/bin/run-tests"]
