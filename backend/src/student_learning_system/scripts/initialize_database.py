"""Initialize the configured database without resetting existing records."""

from student_learning_system.config import load_environment
from student_learning_system.repositories.domain_store import initialize
from student_learning_system.repositories.mysql_store import database_name


def main() -> None:
    load_environment()
    initialize(database_name())


if __name__ == "__main__":
    main()
