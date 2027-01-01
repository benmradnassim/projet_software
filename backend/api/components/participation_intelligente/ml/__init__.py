"""Independent, opt-in ML pipelines for Smart Participation.

These pipelines never run during requests. A management command may train a
candidate after its data gate passes; activation additionally requires an
evaluation pass and a signed local artifact.
"""

