def build(body):
    return body.model_dump(mode="json", exclude={"lesson_date"})
