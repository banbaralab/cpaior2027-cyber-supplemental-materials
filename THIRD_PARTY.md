# Third-party material

The CyBER source in `cyber/` was copied from the WALCOM 2027 experimental materials and is distributed under the included MIT license. [Source artifact](https://github.com/banbaralab/walcom2027-experimental-materials) · [License](LICENSE)

The BNET files in `benchmarks/BBM/` come from the Biodivine Boolean Models collection. Rights and terms for individual models belong to their respective authors or publishers. The collection provides links to the original sources. [BBM repository](https://github.com/sybila/biodivine-boolean-models)

Cargo retrieves CyBER's dependencies, including `biodivine-lib-bdd` and `num-bigint`, under their respective upstream licenses.

The Python driver uses PyBoolNet for basin computation, Biodivine AEON for
Boolean operations, and NetworkX for graph algorithms. Installation uses the
versions listed in [pyboolnet/requirements.txt](pyboolnet/requirements.txt).
